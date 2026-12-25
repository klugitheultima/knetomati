"""Patina: ein Einstieg für Abnutzung (gebackene Texturen) und Verschmutzung (Vertexfarben nach Regeln).

    from patina import patina
    p = patina("alt", {"Lack": {"art": "textur", "basis": (0.20, 0.22, 0.12)}, "Glass": 0},
               parameter={"griffstellen": [(0.0, 1.0, -0.5, 0.15)]})
    p.datei("modell.glb", "modell_patina.glb")        # Vertexfarben (+ Läufer) direkt auf einer fertigen GLB
    p.backen(objekte, groesse=1024)                     # in Blender: Texturen für alle Materialien mit art "textur"

**Stufen:** ``neu``, ``gebraucht``, ``alt`` (oder eine Zahl 0..1). Eine Stufe steuert beide Schichten gemeinsam:
den Abnutzungswert für die Texturmasken (``abnutzung.STUFEN``: 0,08 / 0,5 / 0,92) und Faktoren für die
Verschmutzungsstärken (``verschmutzung.STANDARD`` = „gebraucht“).

**Grundsatz: kein Fleck ohne Grund.** Spuren entstehen nur durch Boden (Spritzwasser), Unterseiten, Kanten (Abrieb,
Abplatzer), Innenecken (Schmutz), Tropfkanten (Laufspuren), Griffstellen, Ladung (Staub oben) und Wasserläufe. Die
Texturmasken werden dafür mit einem Grundfeld (``grund``) begrenzt: auf freien Flächen gibt es keine Abplatzer,
Kratzer, Rostfelder oder Laufspuren. Die Vertexfarben-Regeln haben schon je Wirkung einen Grund.

**Farbregel (glTF und Godot):**  ``Albedo linear = baseColorFactor × baseColorTexture × COLOR_0``. Die Textur ist
als sRGB gespeichert und wird linear gelesen (sRGB 0,5 = 128 ist linear nur 0,214; linear 0,5 ist sRGB 188).
COLOR_0 wirkt nur, wenn die Vertexfarbe aktiv genutzt wird (glTF: Attribut vorhanden; Godot: „Vertex Color use as
Albedo“); ist sie aus, fehlen nur die Spuren, die Grundfarbe bleibt richtig. Daraus folgt:
1. Jede Wirkung steht in genau **einer** Schicht. Materialien mit gebackener Textur (``art: "textur"``) bekommen
   ``baseColorFactor = 1`` und COLOR_0 neutral (1) – sonst wird der Schmutz doppelt dunkel.
2. Läufer-Textur (``laeufer: True``, nur Vertexschicht): Textur neutral linear 0,5 (gespeichert sRGB 188, gelesen
   0,5029), Faktor = alte Farbe / gelesener Neutralwert. **Keine pauschale Verdopplung**, der Faktor bleibt **≤ 1**,
   ungestörte Stellen zeigen genau die alte Farbe (nicht heller). Ist ein Lack heller als 0,5 linear, bekommt sein
   Material eine eigene Läufer-Textur mit angehobenem Neutralwert (``verschmutzung.laeufer_neutral``), statt den
   Faktor über 1 zu heben oder zu kappen. Die Engine muss Faktor **und** Textur multiplizieren.
3. Patina wird **einmal** angewendet. Ein zweiter Lauf auf dieselbe GLB würde die Vertexfarbe quadrieren; deshalb
   steht ``extras.knetomati.patina`` an jedem behandelten Knoten, und ``glb`` verweigert einen zweiten Lauf.
4. **Alpha von COLOR_0 bleibt erhalten** (RGBA rein, RGBA raus). Die Patina wirkt nur auf RGB; Glas und
   BLEND-/MASK-Abziehbilder behalten ihre Vertex-Alpha. Materialien mit Stärke 0 (``"aus"``, Leuchten) behalten
   ihre Vertexfarbe ganz (RGB × 1).
"""
from __future__ import annotations

import fnmatch
import json
import math
import sys
from pathlib import Path

import numpy as np

import _patina_kern as K
import abnutzung as A
import verschmutzung as V

# Faktoren je Stufe. "wert" = Abnutzungsstufe der Texturmasken; "spuren" = Faktor auf Schmutz, Unterseiten,
# Ablagerung, Griffe, Staub; "kanten" = Faktor auf Kantenschmutz/-rost; "hoehe" = Faktor auf die Spritzhöhe;
# "laeufer_dichte" = Dichte der Läufer-Textur.
STUFEN = {
    "neu": {"wert": 0.08, "spuren": 0.35, "kanten": 0.30, "hoehe": 0.6, "laeufer_dichte": 0.25, "min_wert": 0.6},
    "gebraucht": {"wert": 0.50, "spuren": 1.00, "kanten": 1.00, "hoehe": 1.0, "laeufer_dichte": 0.55, "min_wert": 0.35},
    "alt": {"wert": 0.92, "spuren": 1.40, "kanten": 1.60, "hoehe": 1.25, "laeufer_dichte": 0.85, "min_wert": 0.28},
}
STUFEN_NAMEN = tuple(STUFEN)

# Vorgaben je Materialname (fnmatch-Muster, erste Treffer gewinnt; eigene Regeln gehen immer vor).
VORGABEN = [
    ("Light*", 0), ("*Glow*", 0), ("Gap", 0),
    ("Glass*", {"staerke": 0.35, "kanten": False, "verfeinern": False}),
    ("*_Parole", {"staerke": 0.4, "kanten": False, "verfeinern": False}),
    ("*Schild*", {"staerke": 0.4, "kanten": False, "verfeinern": False}),
]

FARBREGEL = ("Albedo linear = baseColorFactor x baseColorTexture x COLOR_0 (COLOR_0 nur bei aktiver Vertexfarbe); "
             "Faktor <= 1; jede Wirkung in genau einer Schicht")
NEUTRAL_LAEUFER = V.NEUTRAL          # linear 0,5 = sRGB 188


# ----------------------------------------------------------------------------------------------------------------------
# Stufe und Regeln
# ----------------------------------------------------------------------------------------------------------------------
def stufe_daten(stufe) -> dict:
    """Faktoren einer Stufe. ``stufe`` = Name oder Zahl 0..1 (Abnutzungswert; dazwischen linear zwischen den
    benannten Stufen). Rückgabe enthält zusätzlich ``name`` (bei Zahlen der nächste Name)."""
    if isinstance(stufe, str):
        if stufe not in STUFEN:
            raise ValueError(f"unbekannte Stufe {stufe!r} (erlaubt: {', '.join(STUFEN_NAMEN)})")
        return {**STUFEN[stufe], "name": stufe}
    x = float(np.clip(float(stufe), 0.0, 1.0))
    namen = list(STUFEN)
    werte = [STUFEN[n]["wert"] for n in namen]
    out = {"wert": x}
    for k in STUFEN["neu"]:
        if k != "wert":
            out[k] = float(np.interp(x, werte, [STUFEN[n][k] for n in namen]))
    out["name"] = namen[int(np.argmin([abs(x - w) for w in werte]))]
    return out


def _regel_roh(regeln, material):
    regeln = regeln or {}
    if material in regeln:
        return regeln[material]
    for muster, r in regeln.items():
        if not muster.startswith("_") and any(c in muster for c in "*?[") and fnmatch.fnmatchcase(material or "", muster):
            return r
    for muster, r in VORGABEN:
        if fnmatch.fnmatchcase(material or "", muster):
            return r
    return regeln.get("_standard", 1.0)


def regel(regeln, material) -> dict:
    """Vollständige Regel für ein Material: ``art`` (``vertex`` | ``textur`` | ``aus``), ``staerke``, ``kanten``,
    ``verfeinern``, ``laeufer``, für Texturen ``basis`` (Lackfarbe linear; None = Farbe des Materials), ``farben``
    (siehe ``abnutzung.FARBEN_STANDARD``), ``massstab``, ``stufe`` (eigene Stufe für dieses Material, optional)."""
    r = _regel_roh(regeln, material)
    if not isinstance(r, dict):
        r = {"staerke": float(r)}
    out = {"art": "vertex", "staerke": 1.0, "kanten": True, "verfeinern": True, "laeufer": False, "basis": None,
           "farben": None, "massstab": None, "stufe": None}
    unbekannt = set(r) - set(out)
    if unbekannt:
        raise ValueError(f"Regel für {material!r}: unbekannte Schlüssel {sorted(unbekannt)}")
    out.update(r)
    if out["art"] not in ("vertex", "textur", "aus"):
        raise ValueError(f"Regel für {material!r}: art muss vertex, textur oder aus sein")
    if out["staerke"] <= 0:
        out["art"] = "aus"
    if out["art"] == "textur" and out["laeufer"]:
        raise ValueError(f"Regel für {material!r}: Läufer nur in der Vertexschicht, nicht zusammen mit einer "
                         "gebackenen Textur (sonst doppelter Farbfaktor)")
    return out


# ----------------------------------------------------------------------------------------------------------------------
# Grundfeld: kein Fleck ohne Grund
# ----------------------------------------------------------------------------------------------------------------------
def grund(p, n, *, kante=None, innenecke=None, tropf=None, boden=0.0, hoehe=1.0, wert=0.5, griffstellen=(),
          staub_oben_y=None, staub_band=0.6, teile=False):
    """Grundfeld 0..1 je Punkt: wie stark an dieser Stelle eine Ursache für Spuren liegt.

    Ursachen: ``kante`` (Abstand zur konvexen Kante, m), ``innenecke`` (Abstand zur konkaven Kante), ``tropf``
    (Laufspur-Maß aus ``abnutzung.unter_kanten``), Boden (Spritzhöhe aus ``boden``/``hoehe``/``wert``), Unterseiten,
    ``griffstellen`` [(x, y, z, r)], Ladung (Band unter ``staub_oben_y``). ``teile=True`` gibt zusätzlich die
    einzelnen Felder zurück."""
    p = np.asarray(p, dtype=np.float64).reshape(-1, 3)
    n = np.asarray(n, dtype=np.float64).reshape(-1, 3)
    N = len(p)
    w = float(np.clip(wert, 0, 1))
    f = {}
    f["kante"] = np.zeros(N) if kante is None else np.exp(-np.asarray(kante) / (0.012 + 0.05 * w))
    f["innenecke"] = np.zeros(N) if innenecke is None else np.exp(-np.asarray(innenecke) / (0.02 + 0.05 * w))
    # Spritzwasser: bis höchstens ein Drittel der Objekthöhe, stark nur dicht am Boden (sonst wird die ganze
    # untere Hälfte fleckig)
    spritz = max(min(0.35 * float(hoehe), 0.1 + 0.3 * w), 0.05)
    f["boden"] = A.schwelle(1.0 - (p[:, 1] - float(boden)) / spritz, 0.0, 1.0) ** 2 * 0.8
    f["unterseite"] = A.schwelle(-n[:, 1], 0.2, 0.8)
    f["tropf"] = np.zeros(N) if tropf is None else np.clip(np.asarray(tropf, dtype=np.float64), 0, 1)
    g = np.zeros(N)
    for x, y, z, r in griffstellen or ():
        d = np.linalg.norm(p - np.array([x, y, z], dtype=np.float64), axis=1) / max(float(r), 1e-6)
        g = np.maximum(g, np.clip(1.0 - d, 0, 1))
    f["griff"] = g
    if staub_oben_y is not None:
        d = (float(staub_oben_y) - p[:, 1]) / max(float(staub_band), 1e-6)
        f["ladung"] = np.where(d >= -0.05, np.clip(1.0 - d, 0, 1), 0.0)
    else:
        f["ladung"] = np.zeros(N)
    gesamt = np.clip(np.max(np.stack(list(f.values())), axis=0), 0, 1)
    return (gesamt, f) if teile else gesamt


# ----------------------------------------------------------------------------------------------------------------------
# Patina
# ----------------------------------------------------------------------------------------------------------------------
class Patina:
    """Ergebnis von ``patina(stufe, regeln)``: aufgelöste Stufe, Regeln je Material und Parameter beider Schichten."""

    def __init__(self, stufe="gebraucht", regeln=None, parameter=None, seed=1):
        self.stufe = stufe_daten(stufe)
        self.regeln = dict(regeln or {})
        for m in self.regeln:                     # früh prüfen
            if m != "_standard":
                regel(self.regeln, m)
        regel(self.regeln, "_irgendein_material")
        self.seed = int(seed)
        self.eingabe = dict(parameter or {})
        unbekannt = set(self.eingabe) - set(V.STANDARD) - {"tropf_laenge", "massstab"}
        if unbekannt:
            raise ValueError(f"unbekannte Parameter {sorted(unbekannt)}")
        self.parameter = self._vertex_parameter()

    # -- Stufe -> Parameter der Vertexschicht ----------------------------------------------------------------------
    def _vertex_parameter(self):
        s = self.stufe
        P = dict(V.STANDARD)
        for k in ("schmutz_staerke", "unterseite_staerke", "ablage_staerke", "griff_staerke", "staub_staerke"):
            P[k] = V.STANDARD[k] * s["spuren"]
        P["kanten_staerke"] = V.STANDARD["kanten_staerke"] * s["kanten"]
        P["schmutz_hoehe"] = V.STANDARD["schmutz_hoehe"] * s["hoehe"]
        P["schlieren"] = V.STANDARD["schlieren"] * min(s["spuren"], 1.0)
        P["min_wert"] = s["min_wert"]
        P["seed"] = self.seed
        P.update({k: v for k, v in self.eingabe.items() if k in V.STANDARD})
        return P

    def regel(self, material):
        return regel(self.regeln, material)

    @property
    def wert(self):
        return self.stufe["wert"]

    def beschreibung(self, material=None):
        """Kurzbeschreibung für extras/Manifest."""
        d = {"stufe": self.stufe["name"], "wert": round(self.wert, 3), "seed": self.seed, "farbregel": FARBREGEL}
        if material is not None:
            r = self.regel(material)
            d["schicht"] = r["art"] + ("+laeufer" if r["laeufer"] else "")
            d["staerke"] = r["staerke"]
        return d

    # -- Texturschicht (Rechenteil) ---------------------------------------------------------------------------------
    def grund(self, p, n, **kw):
        kw.setdefault("wert", self.wert)
        kw.setdefault("griffstellen", self.parameter.get("griffstellen") or ())
        kw.setdefault("staub_oben_y", self.parameter.get("staub_oben_y"))
        kw.setdefault("staub_band", self.parameter.get("staub_band", 0.6))
        return grund(p, n, **kw)

    def masken(self, p, n, *, kante=None, innenecke=None, tropf=None, boden=None, hoehe=1.0, seed=None,
               massstab=1.0, wert=None, mit_grund=True):
        """``abnutzung.masken`` mit Stufe dieser Patina und Grundfeld (kein Fleck ohne Grund).
        Griffstellen machen zusätzlich Abrieb (blank gegriffen), Ladung zusätzlich Staub."""
        boden = self.parameter["boden_y"] if boden is None else boden
        w = self.wert if wert is None else float(wert)
        g, teile = self.grund(p, n, kante=kante, innenecke=innenecke, tropf=tropf, boden=boden, hoehe=hoehe, wert=w,
                              teile=True)
        mk = A.masken(p, n, w, kante=kante, innenecke=innenecke, tropf=tropf, boden=boden, hoehe=hoehe,
                      seed=self.seed if seed is None else seed, massstab=massstab, grund=g if mit_grund else None)
        if mit_grund:
            mk["abrieb"] = np.maximum(mk["abrieb"], teile["griff"] ** 1.5 * A.schwelle(w, 0.05, 0.5) * 0.8)
            mk["schmutz"] = np.maximum(mk["schmutz"], teile["griff"] * 0.35 * w)
            mk["staub"] = np.maximum(mk["staub"], teile["ladung"] * float(self.parameter.get("staub_staerke", 0))
                                     * (0.5 + 0.5 * w))
        mk["grund"] = g
        return mk

    def textur_farbe(self, p, n, basis, *, kante=None, innenecke=None, tropf=None, boden=None, hoehe=1.0, seed=None,
                     massstab=1.0, farben=None, wert=None):
        """Farbe, Rauheit, Metall, Höhe für Texel: Masken + ``abnutzung.lack_farbe``."""
        w = self.wert if wert is None else float(wert)
        mk = self.masken(p, n, kante=kante, innenecke=innenecke, tropf=tropf, boden=boden, hoehe=hoehe, seed=seed,
                         massstab=massstab, wert=w)
        rgb, rau, met, h = A.lack_farbe(basis, mk, farben=farben, stufe=w)
        return {"rgb": rgb, "rauheit": rau, "metall": met, "hoehe": h, "masken": mk}

    def farbe_fn(self, kanten, basis, *, hoehe, boden=None, massstab=None, tropf_laenge=None):
        """Funktion für ``abnutzung.textur_backen``: ``kanten`` = {objektname: (konvex, konkav)} in Dateiachsen,
        ``basis`` = {material: (r, g, b) linear}. Material-Regeln (``farben``, ``massstab``, ``stufe``) gelten."""
        boden = self.parameter["boden_y"] if boden is None else boden
        ms = massstab or self.eingabe.get("massstab") or (0.7 if hoehe < 0.6 else 1.0)
        tl = tropf_laenge or self.eingabe.get("tropf_laenge") or min(0.6, max(0.15, 0.3 * hoehe))
        leer = np.zeros((0, 2, 3))

        def fn(p, n, info):
            N = len(p)
            out = {"rgb": np.zeros((N, 3)), "rauheit": np.zeros(N), "metall": np.zeros(N), "hoehe": np.zeros(N)}
            for name in np.unique(info["objekt"]):
                kv, kk = kanten.get(name, (leer, leer))
                for k, matn in enumerate(sorted(basis)):
                    s = (info["objekt"] == name) & (info["material"] == matn)
                    if not s.any():
                        continue
                    r = self.regel(matn)
                    d_k = A.abstand_zu_strecken(p[s], kv, radius=0.12)
                    d_i = A.abstand_zu_strecken(p[s], kk, radius=0.12)
                    tropf = A.unter_kanten(p[s], n[s], kv, laenge=tl, quer=0.003)
                    w = stufe_daten(r["stufe"])["wert"] if r["stufe"] is not None else None
                    e = self.textur_farbe(p[s], n[s], basis[matn], kante=d_k, innenecke=d_i, tropf=tropf, boden=boden,
                                          hoehe=hoehe, seed=self.seed + 50 * k, massstab=r["massstab"] or ms,
                                          farben=r["farben"], wert=w)
                    for key in out:
                        out[key][s] = e[key]
            return out
        return fn

    # -- Vertexschicht (fertige GLB, ohne Blender) ------------------------------------------------------------------
    def _vertex_regeln(self, materialien):
        out = {}
        for m in materialien:
            r = self.regel(m)
            if r["art"] != "vertex":
                out[m] = {"staerke": 0.0, "kanten": False, "verfeinern": False, "laeufer": False}
            else:
                out[m] = {k: r[k] for k in ("staerke", "kanten", "verfeinern", "laeufer")}
        return out

    def vertexfarben(self, prims, welt=None, kanten=None, kachel_m=4.0, verfeinern=True):
        """``verschmutzung.verschmutzen`` mit den Parametern dieser Stufe. Materialien mit ``art`` textur/aus
        bekommen neutrale Vertexfarbe (vorhandene Farben bleiben)."""
        P = dict(self.parameter)
        if not verfeinern:
            P["max_kante"] = None
        return V.verschmutzen(prims, P, self._vertex_regeln({q["material"] for q in prims}), welt=welt,
                              kanten=kanten, kachel_m=kachel_m)

    def laeufer_bild(self, groesse=512, neutral=NEUTRAL_LAEUFER):
        """Läufer-Textur (linear, Zeile 0 = Oberkante) mit Dichte nach Stufe. ``neutral`` linear (Standard 0,5)."""
        return V.laeufer_textur(groesse, groesse, seed=self.seed + 2, dichte=self.stufe["laeufer_dichte"],
                                neutral=neutral)

    def glb(self, g, knoten=None, kachel_m=4.0, nochmal=False):
        """Vertexschicht auf ein ``core.dienste.glb_skin.Glb`` anwenden (alle Mesh-Knoten oder ``knoten`` = Pfade).

        Kanten werden einmal über alle Knoten in Weltlage bestimmt (Stöße zwischen Teilen zählen). Geskinnte Knoten
        werden nicht verfeinert (Gewichte bleiben gültig). Materialien mit Läufern bekommen die Läufer-Textur und den
        Faktor-Ausgleich. Gibt einen Bericht zurück."""
        gs = _glb_skin()
        W = gs.welt_matrizen(g)
        pfade = g.pfade()
        idx = {p: i for i, p in pfade.items()}
        if knoten is None:
            knoten = [p for i, p in sorted(pfade.items()) if "mesh" in g.j["nodes"][i]]
        bereits = [p for p in knoten if (g.j["nodes"][idx[p]].get("extras", {}).get("knetomati", {}) or {}).get("patina")]
        if bereits and not nochmal:
            raise ValueError("Patina ist schon angewendet (Vertexfarbe würde doppelt wirken): " + ", ".join(bereits))
        mats = g.j.get("materials", [])
        tex_mats = {m["name"] for m in mats if m.get("pbrMetallicRoughness", {}).get("baseColorTexture")}
        T = []
        daten = {}
        for p in knoten:
            M = W[idx[p]]
            daten[p] = gs.mesh_daten(g, p)
            for q in daten[p]:
                wp = np.asarray(q["positionen"], dtype=np.float64) @ M[:3, :3].T + M[:3, 3]
                T.append(wp[np.asarray(q["indizes"]).reshape(-1, 3)])
        kanten = K.scharfe_kanten(np.concatenate(T) if T else np.zeros((0, 3, 3)), None,
                                  self.parameter["kanten_winkel"], genau=1e-4, getrennt=False)
        bericht = {"patina": self.beschreibung(), "kanten": int(len(kanten)), "knoten": {}, "laeufer": [],
                   "hinweise": []}
        laeufer = set()
        for p in knoten:
            node = g.j["nodes"][idx[p]]
            vorher = sum(len(np.asarray(q["indizes"]).reshape(-1)) // 3 for q in daten[p])
            for q in daten[p]:
                r = self.regel(q["material"])
                if r["laeufer"] and q["material"] in tex_mats:
                    raise ValueError(f"{q['material']}: hat schon eine Grundfarb-Textur, Läufer nicht möglich")
                if r["laeufer"]:
                    laeufer.add(q["material"])
            neu = self.vertexfarben(daten[p], welt=W[idx[p]], kanten=kanten, kachel_m=kachel_m,
                                    verfeinern="skin" not in node)
            gs.mesh_ersetzen(g, p, neu)
            node = g.j["nodes"][idx[p]]
            node.setdefault("extras", {}).setdefault("knetomati", {})["patina"] = self.beschreibung()
            bericht["knoten"][p] = {"dreiecke_vorher": vorher,
                                    "dreiecke_nachher": sum(len(np.asarray(q["indizes"]).reshape(-1)) // 3
                                                            for q in neu)}
        for m in g.j.get("materials", []):
            ex = m.setdefault("extras", {}).setdefault("knetomati", {})
            ex["patina"] = self.beschreibung(m["name"])
        if laeufer:
            # Je benötigtem Neutralwert eine Textur: dunkle Lacke teilen sich 0,5 (sRGB 188), hellere bekommen einen
            # angehobenen Neutralwert, damit der Faktor <= 1 bleibt und ungestörte Stellen genau die alte Farbe zeigen.
            texturen = {}
            samp = None
            for m in g.j["materials"]:
                if m["name"] not in laeufer:
                    continue
                pbr = m.setdefault("pbrMetallicRoughness", {})
                alt = list(pbr.get("baseColorFactor", [1, 1, 1, 1]))
                n = V.laeufer_neutral([alt], NEUTRAL_LAEUFER)
                code = K.neutral_gespeichert(n)[0]
                if code not in texturen:
                    if samp is None:
                        g.j.setdefault("samplers", []).append({"magFilter": 9729, "minFilter": 9987, "wrapS": 10497,
                                                               "wrapT": 10497})
                        samp = len(g.j["samplers"]) - 1
                    name = "Patina_Laeufer" if code == K.neutral_gespeichert(NEUTRAL_LAEUFER)[0] \
                        else f"Patina_Laeufer_{code}"
                    bild = g.bild_neu(_png(self.laeufer_bild(neutral=n)), name=name)
                    g.j.setdefault("textures", []).append({"sampler": samp, "source": bild, "name": name})
                    texturen[code] = len(g.j["textures"]) - 1
                pbr["baseColorFactor"] = V.material_faktor(alt, n)
                pbr["baseColorTexture"] = {"index": texturen[code]}
                m.setdefault("extras", {}).setdefault("knetomati", {})["laeufer_neutral"] = {
                    "linear": round(n, 5), "srgb8": code, "farbe_alt": [round(float(x), 5) for x in alt[:3]]}
                if code != K.neutral_gespeichert(NEUTRAL_LAEUFER)[0]:
                    bericht["hinweise"].append(f"{m['name']}: Lack heller als {NEUTRAL_LAEUFER} linear, eigene "
                                               f"Läufer-Textur mit Neutralwert {n:.3f} linear (sRGB {code}); "
                                               "Faktor bleibt <= 1, Rostläufer hellen dort weniger auf")
            bericht["laeufer"] = sorted(laeufer)
        return bericht

    def datei(self, quelle, ziel, knoten=None, kachel_m=4.0):
        """GLB lesen, ``glb`` anwenden, speichern. Gibt den Bericht zurück."""
        gs = _glb_skin()
        g = gs.Glb.lesen(quelle)
        b = self.glb(g, knoten=knoten, kachel_m=kachel_m)
        g.speichern(ziel)
        return b

    # -- Texturschicht in Blender -----------------------------------------------------------------------------------
    def backen(self, objekte, materialien=None, groesse=1024, endung="", gewichte=None, hoehe=None, boden=None,
               name=None, normal_staerke=1.0):
        """In Blender: Texturen für alle Materialien mit ``art: "textur"`` backen (ein gemeinsamer Atlas über
        ``objekte``, z. B. LOD0 + LOD1 + Zerstört). Materialien bekommen Farbe/ORM/Normalen und ``endung`` an den
        Namen (z. B. ``_Alt`` für Stufen-Varianten). Vertexfarbe der texturierten Flächen wird neutral (1).
        Gibt {material_alt: material_neu, "_bilder": {...}} zurück."""
        import bpy  # noqa: F401
        alle_mats = {m.name for o in objekte for m in o.data.materials if m is not None}
        materialien = sorted(materialien or [m for m in alle_mats if self.regel(m)["art"] == "textur"])
        if not materialien:
            return {}
        basis = {}
        for mn in materialien:
            r = self.regel(mn)
            if r["basis"] is not None:
                basis[mn] = np.asarray(r["basis"], dtype=np.float64)[:3]
            else:
                mat = bpy.data.materials[mn]
                pb = mat.node_tree.nodes.get("Principled BSDF") if mat.use_nodes else None
                c = pb.inputs["Base Color"].default_value if pb is not None else mat.diffuse_color
                basis[mn] = np.array(c[:3], dtype=np.float64)
        kanten = {}
        zmin, zmax = math.inf, -math.inf
        for o in objekte:
            pos, nrm, uv, mat = A.netz_daten(o)
            if len(pos) == 0:
                continue
            P, T, _ = A.verschweissen(pos.reshape(-1, 3), np.arange(len(pos) * 3).reshape(-1, 3))
            kanten[o.name] = A.scharfe_kanten(P, T, 30.0)
            zmin, zmax = min(zmin, pos[..., 1].min()), max(zmax, pos[..., 1].max())
        if boden is None:
            boden = self.eingabe["boden_y"] if "boden_y" in self.eingabe else zmin
        hoehe = hoehe or max(zmax - boden, 0.05)
        A.uv_atlas(objekte, gewichte=gewichte, materialien=set(materialien))
        fn = self.farbe_fn(kanten, basis, hoehe=hoehe, boden=boden)
        bilder = A.textur_backen(objekte, set(materialien), groesse, fn)
        name = name or (materialien[0] + endung)
        img_c = A.bild_anlegen(f"{name}_farbe", bilder["rgb"])
        orm = np.stack([np.ones_like(bilder["rauheit"]), bilder["rauheit"], bilder["metall"]], -1)
        img_orm = A.bild_anlegen(f"{name}_orm", orm, linear=True)
        img_n = A.bild_anlegen(f"{name}_normal", A.hoehe_zu_normalen(bilder["hoehe"], staerke=1.0), linear=True)
        umbenannt = {}
        for mn in materialien:
            mat = bpy.data.materials[mn]
            A.material_mit_textur(mat, img_c, img_orm, img_n, normal_staerke=normal_staerke)
            pb = mat.node_tree.nodes["Principled BSDF"]
            pb.inputs["Roughness"].default_value = 1.0
            pb.inputs["Metallic"].default_value = 1.0
            mat["knetomati_patina"] = json.dumps(self.beschreibung(mn), ensure_ascii=False)
            if endung:
                mat.name = mn + endung
            umbenannt[mn] = mat.name
        # Vertexfarbe der texturierten Flächen neutral (Farbregel 1)
        for o in objekte:
            me = o.data
            attr = me.color_attributes.active_color
            if attr is None:
                continue
            idx_tex = {k for k, m in enumerate(me.materials) if m is not None and m.name in umbenannt.values()}
            c = np.zeros(len(attr.data) * 4, dtype=np.float32)
            attr.data.foreach_get("color", c)
            c = c.reshape(-1, 4)
            if attr.domain == "CORNER":
                pm = np.zeros(len(me.loops), dtype=np.int64)
                for poly in me.polygons:
                    pm[poly.loop_start:poly.loop_start + poly.loop_total] = poly.material_index
                c[np.isin(pm, list(idx_tex)), :3] = 1.0
            else:
                for poly in me.polygons:
                    if poly.material_index in idx_tex:
                        c[list(poly.vertices), :3] = 1.0
            attr.data.foreach_set("color", c.reshape(-1))
        umbenannt["_bilder"] = {"farbe": img_c.name, "orm": img_orm.name, "normal": img_n.name,
                                "belegt": float(bilder["_maske"].mean())}
        return umbenannt


def patina(stufe="gebraucht", regeln=None, parameter=None, seed=1) -> Patina:
    """Gemeinsamer Einstieg. ``stufe``: ``neu`` | ``gebraucht`` | ``alt`` | Zahl 0..1.

    ``regeln`` je Materialname (auch fnmatch-Muster wie ``"Steel*"``), Wert = Zahl (Stärke, 0 = aus) oder dict
    ``{"art": "vertex"|"textur"|"aus", "staerke", "kanten", "verfeinern", "laeufer", "basis", "farben", "massstab",
    "stufe"}``; ``"_standard"`` für alle übrigen. Vorgaben: Leuchten/Glow/Gap aus, Glas/Parole/Schild schwach.
    ``parameter``: Schlüssel aus ``verschmutzung.STANDARD`` (``boden_y``, ``griffstellen``, ``staub_oben_y`` …),
    dazu ``massstab`` und ``tropf_laenge`` für die Texturschicht."""
    return Patina(stufe, regeln, parameter, seed)


# ----------------------------------------------------------------------------------------------------------------------
def _glb_skin():
    prog = Path(__file__).resolve().parents[2]
    if str(prog) not in sys.path:
        sys.path.insert(0, str(prog))
    from core.dienste import glb_skin
    return glb_skin


def _png(rgb_linear):
    import io

    from PIL import Image
    b = io.BytesIO()
    Image.fromarray(K.srgb8(rgb_linear), "RGB").save(b, "PNG", optimize=True)
    return b.getvalue()
