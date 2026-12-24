"""Kleine Demo-GLBs für Tests (neutral, ohne echte Projektdaten): Fahrzeug mit Drehturm/Rohr und eine Figur mit Skelett."""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path


class _Bau:
    def __init__(self):
        self.bin = bytearray()
        self.views, self.acc = [], []

    def daten(self, fmt: str, werte, typ: str, ctype: int, minmax=False, ziel=None) -> int:
        start = len(self.bin)
        for w in werte:
            self.bin += struct.pack("<" + fmt, *(w if isinstance(w, (list, tuple)) else [w]))
        while len(self.bin) % 4:
            self.bin += b"\0"
        v = {"buffer": 0, "byteOffset": start, "byteLength": len(self.bin) - start}
        if ziel:
            v["target"] = ziel
        self.views.append(v)
        a = {"bufferView": len(self.views) - 1, "componentType": ctype, "count": len(werte), "type": typ}
        if minmax:
            spalten = list(zip(*[w if isinstance(w, (list, tuple)) else [w] for w in werte]))
            a["min"] = [min(s) for s in spalten]
            a["max"] = [max(s) for s in spalten]
        self.acc.append(a)
        return len(self.acc) - 1

    def kasten(self, lo, hi) -> dict:
        x0, y0, z0 = lo
        x1, y1, z1 = hi
        v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        idx = [0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 3, 7, 6, 3, 6, 2, 1, 2, 6, 1, 6, 5, 0, 4, 7, 0, 7, 3]
        p = self.daten("3f", v, "VEC3", 5126, True)
        i = self.daten("H", idx, "SCALAR", 5123)
        return {"primitives": [{"attributes": {"POSITION": p}, "indices": i, "material": 0}]}

    def schreiben(self, pfad: Path, j: dict):
        j.update({"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(self.bin)}], "bufferViews": self.views,
                  "accessors": self.acc, "materials": [{"name": "grau"}]})
        jb = json.dumps(j).encode()
        jb += b" " * (-len(jb) % 4)
        gesamt = 12 + 8 + len(jb) + 8 + len(self.bin)
        Path(pfad).write_bytes(struct.pack("<4sII", b"glTF", 2, gesamt) + struct.pack("<I4s", len(jb), b"JSON") + jb
                               + struct.pack("<I4s", len(self.bin), b"BIN\0") + bytes(self.bin))


def _quat(achse, grad):
    s = math.sin(math.radians(grad) / 2)
    return [achse[0] * s, achse[1] * s, achse[2] * s, math.cos(math.radians(grad) / 2)]


def fahrzeug(pfad: Path) -> Path:
    """Wanne (fest), Turm (dreht um Y, frei), Rohr am Turm (kippt um X, −20 … +20°, abhängige Untergrenze).
    Clips: „Schwenk“ (Turm 0 → 90°, berührt nichts) und „Senken“ (Rohr 0 → −20°, schneidet die Wanne)."""
    b = _Bau()
    meshes = [b.kasten((-2, 0, -3), (2, 1, 3)),                 # Wanne
              b.kasten((-1, 0, -1), (1, 0.6, 1)),               # Turm (lokal, steht 2 cm über der Wanne)
              b.kasten((-0.1, -0.1, -3), (0.1, 0.1, 0.2))]      # Rohr (lokal; Wurzel steckt im Turm)
    je_grad = [-0.35] * 360
    for g in range(170, 191):
        je_grad[g] = -0.05                                      # nach hinten (über dem Heck) weniger tief
    nodes = [
        {"name": "Wanne", "mesh": 0, "extras": {"knetomati": {"teil": "Wanne", "art": "ki"}}},
        {"name": "Turm", "mesh": 1, "translation": [0, 1.02, 0], "children": [2],
         "extras": {"knetomati": {"teil": "Turm", "art": "abgetrennt",
                                  "beweglich": {"art": "drehen", "achse": [0, 1, 0], "punkt": [0, 1.02, 0], "gelenk": "Turm"}}}},
        {"name": "Rohr", "mesh": 2, "translation": [0, 0.3, -1],
         "extras": {"knetomati": {"teil": "Rohr", "art": "abgetrennt", "eltern": "Turm",
                                  "beweglich": {"art": "drehen", "achse": [1, 0, 0], "punkt": [0, 1.32, -1],
                                                "grenzen": [-20, 20], "gelenk": "Rohr"}},
                    "senkung_grenzen": {"einheit": "rad", "je_grad_min_rad": je_grad, "max_rad": 0.349}}},
        {"name": "Kollision-colonly", "mesh": 0, "translation": [0, 0, 0]},
    ]
    t = b.daten("f", [0.0, 0.5, 1.0], "SCALAR", 5126, True)
    r_turm = b.daten("4f", [_quat((0, 1, 0), 0), _quat((0, 1, 0), 45), _quat((0, 1, 0), 90)], "VEC4", 5126)
    r_rohr = b.daten("4f", [_quat((1, 0, 0), 0), _quat((1, 0, 0), -10), _quat((1, 0, 0), -20)], "VEC4", 5126)
    anim = [{"name": "Schwenk", "samplers": [{"input": t, "output": r_turm}],
             "channels": [{"sampler": 0, "target": {"node": 1, "path": "rotation"}}]},
            {"name": "Senken", "samplers": [{"input": t, "output": r_rohr}],
             "channels": [{"sampler": 0, "target": {"node": 2, "path": "rotation"}}]}]
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [0, 1, 3]}], "nodes": nodes, "meshes": meshes, "animations": anim})
    return Path(pfad)


def figur(pfad: Path) -> Path:
    """Säule aus zwei Knochen (Becken, Oberkörper) mit Skin und Clip „Winken“."""
    b = _Bau()
    v, joints, weights = [], [], []
    for y in (0.0, 0.5, 1.0, 1.5, 2.0):
        for x, z in ((-0.2, -0.2), (0.2, -0.2), (0.2, 0.2), (-0.2, 0.2)):
            v.append((x, y, z))
            j1 = 1 if y >= 1.0 else 0
            joints.append((j1, 0, 0, 0))
            weights.append((1.0, 0.0, 0.0, 0.0))
    idx = []
    for r in range(4):
        for k in range(4):
            a, c = r * 4 + k, r * 4 + (k + 1) % 4
            idx += [a, c, a + 4, c, c + 4, a + 4]
    p = b.daten("3f", v, "VEC3", 5126, True)
    jj = b.daten("4H", joints, "VEC4", 5123)
    ww = b.daten("4f", weights, "VEC4", 5126)
    ii = b.daten("H", idx, "SCALAR", 5123)
    ibm = b.daten("16f", [[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1],
                          [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, -1, 0, 1]], "MAT4", 5126)
    t = b.daten("f", [0.0, 0.5, 1.0], "SCALAR", 5126, True)
    r = b.daten("4f", [_quat((0, 0, 1), 0), _quat((0, 0, 1), 30), _quat((0, 0, 1), 0)], "VEC4", 5126)
    nodes = [{"name": "Becken", "children": [1]}, {"name": "Oberkoerper", "translation": [0, 1, 0]},
             {"name": "Koerper", "mesh": 0, "skin": 0}, {"name": "Rig", "children": [0, 2]}]
    meshes = [{"primitives": [{"attributes": {"POSITION": p, "JOINTS_0": jj, "WEIGHTS_0": ww}, "indices": ii, "material": 0}]}]
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [3]}], "nodes": nodes, "meshes": meshes,
                       "skins": [{"joints": [0, 1], "inverseBindMatrices": ibm}],
                       "animations": [{"name": "Winken", "samplers": [{"input": t, "output": r}],
                                       "channels": [{"sampler": 0, "target": {"node": 1, "path": "rotation"}}]}]})
    return Path(pfad)


def klappwand(pfad: Path, extras_zustaende: list | None = None) -> Path:
    """Ständer mit zwei Klappflügeln an Scharnieren (Ruhelage: eingeklappt nach hinten, je ±90° um Y).
    Clips: „eingeklappt“ und „ausgefahren“ (reine Posen), „ausfahren“ und „einklappen“ (Bewegung zwischen beiden),
    „wackeln“ (Schleife: Flügel halb auf und wieder zu) und „Antrieb“ (dreht nur einen Knoten ohne Netz)."""
    b = _Bau()
    meshes = [b.kasten((-0.05, 0, -0.05), (0.05, 1, 0.05)),       # Ständer
              b.kasten((-1, 0, -0.02), (0, 1, 0.02)),             # Flügel links (Scharnier bei x = 0)
              b.kasten((0, 0, -0.02), (1, 1, 0.02))]              # Flügel rechts
    zu_l, zu_r, auf = _quat((0, 1, 0), -90), _quat((0, 1, 0), 90), _quat((0, 1, 0), 0)
    nodes = [
        {"name": "Staender", "mesh": 0, "children": [1, 2, 3]},
        {"name": "Fluegel_L", "mesh": 1, "translation": [-0.05, 0, 0], "rotation": zu_l},
        {"name": "Fluegel_R", "mesh": 2, "translation": [0.05, 0, 0], "rotation": zu_r},
        {"name": "Welle", "translation": [0, 0.5, 0]},
    ]
    t2 = b.daten("f", [0.0, 0.1], "SCALAR", 5126, True)
    t3 = b.daten("f", [0.0, 0.25, 0.5], "SCALAR", 5126, True)

    def rot(*qs):
        return b.daten("4f", list(qs), "VEC4", 5126)

    def clip(name, zeit, l, r):
        return {"name": name, "samplers": [{"input": zeit, "output": l}, {"input": zeit, "output": r}],
                "channels": [{"sampler": 0, "target": {"node": 1, "path": "rotation"}},
                             {"sampler": 1, "target": {"node": 2, "path": "rotation"}}]}
    halb_l, halb_r = _quat((0, 1, 0), -45), _quat((0, 1, 0), 45)
    anim = [clip("ausfahren", t3, rot(zu_l, halb_l, auf), rot(zu_r, halb_r, auf)),
            clip("ausgefahren", t2, rot(auf, auf), rot(auf, auf)),
            clip("eingeklappt", t2, rot(zu_l, zu_l), rot(zu_r, zu_r)),
            clip("einklappen", t3, rot(auf, halb_l, zu_l), rot(auf, halb_r, zu_r)),
            clip("wackeln", t3, rot(zu_l, _quat((0, 1, 0), -60), zu_l), rot(zu_r, _quat((0, 1, 0), 60), zu_r)),
            {"name": "Antrieb", "samplers": [{"input": t3, "output": rot(auf, _quat((1, 0, 0), 90), _quat((1, 0, 0), 180))}],
             "channels": [{"sampler": 0, "target": {"node": 3, "path": "rotation"}}]}]
    szene = {"nodes": [0]}
    if extras_zustaende is not None:
        szene["extras"] = {"zustaende": extras_zustaende}
    b.schreiben(pfad, {"scene": 0, "scenes": [szene], "nodes": nodes, "meshes": meshes, "animations": anim})
    return Path(pfad)
