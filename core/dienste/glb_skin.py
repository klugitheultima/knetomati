"""Animierte (geskinnte) GLB-Dateien bearbeiten, ohne Skelett, Bindematrizen und Clips anzufassen.

- ``Glb.lesen`` / ``speichern``: JSON + BIN lesen und kompakt neu schreiben (nur benutzte Daten, je Accessor eine
  eigene, ausgerichtete bufferView). Knoten-TRS, Skins, inverse Bindematrizen und Animationen werden byte-genau
  übernommen.
- ``auszug``: nur bestimmte Mesh-Knoten behalten (z. B. eine Detailstufe), alle Knoten ohne Mesh (Gelenke,
  Anbaupunkte) bleiben mit Pfad, Pivot und extras erhalten.
- ``mesh_ersetzen``: Geometrie eines Mesh-Knotens austauschen (Primitives je Material), Knoten, Skin und
  Mesh-Name/extras bleiben.
- ``gewichte_normal``: Einflüsse je Vertex auf höchstens vier begrenzen und normalisieren.
- ``pruefen`` / ``rig_vergleich``: Skinning prüfen (Gelenke, Einflüsse, Summen, Clips) und zwei Dateien auf
  gleiches Rig vergleichen (wahlweise mit erlaubten Zusätzen).
- ``welt_matrizen`` / ``gelenke_anhaengen`` / ``kanal_setzen``: Ruhepose als Weltmatrizen, zusätzliche Gelenke
  hinten an einen Skin anhängen (bestehende Gelenke, Reihenfolge und Bindematrizen bleiben), Animationskanal
  in einen Clip schreiben.
"""
from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

from core.dienste import _datei as d

_TYP = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_CODE = {np.dtype(v).str.lstrip("<|"): k for k, v in _TYP.items()}
_ANZ = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}
_TYPNAME = {1: "SCALAR", 2: "VEC2", 3: "VEC3", 4: "VEC4", 16: "MAT4"}
_VERTEX, _INDEX = 34962, 34963


def _ausrichten(b: bytearray, n: int = 4) -> None:
    while len(b) % n:
        b.append(0)


class Glb:
    """GLB im Speicher. Neue Daten werden als Arrays gehalten und erst beim Speichern gepackt."""

    def __init__(self, j: dict, bin_: bytes):
        self.j = j
        self.bin = bin_
        self._neu: dict[int, np.ndarray] = {}   # Accessor-Index -> Daten (neu angelegt)
        self._bilder: dict[int, bytes] = {}      # Bild-Index -> Bytes (neu angelegt, eingebettet)

    # ---- Lesen / Schreiben -------------------------------------------------------------------
    @classmethod
    def lesen(cls, pfad) -> "Glb":
        roh = Path(pfad).read_bytes()
        if roh[:4] != b"glTF":
            raise ValueError(f"Keine GLB-Datei: {pfad}")
        j, bin_ = None, b""
        pos = 12
        while pos + 8 <= len(roh):
            laenge, typ = struct.unpack_from("<II", roh, pos)
            daten = roh[pos + 8: pos + 8 + laenge]
            if typ == 0x4E4F534A:
                j = json.loads(daten.decode("utf-8"))
            elif typ == 0x004E4942 and not bin_:
                bin_ = bytes(daten)
            pos += 8 + laenge
        if j is None:
            raise ValueError(f"GLB ohne JSON: {pfad}")
        return cls(j, bin_)

    def roh(self, i: int) -> np.ndarray:
        """Accessor als Array (n, k) im gespeicherten Typ (nicht normalisiert)."""
        if i in self._neu:
            return self._neu[i]
        a = self.j["accessors"][i]
        if a.get("sparse"):
            raise ValueError("Sparse-Accessoren werden nicht unterstützt")
        n, k = a["count"], _ANZ[a["type"]]
        dt = np.dtype(_TYP[a["componentType"]]).newbyteorder("<")
        if "bufferView" not in a:
            return np.zeros((n, k), dtype=dt)
        bv = self.j["bufferViews"][a["bufferView"]]
        start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        breite = dt.itemsize * k
        schritt = bv.get("byteStride") or breite
        if schritt == breite:
            return np.frombuffer(self.bin, dtype=dt, count=n * k, offset=start).reshape(n, k).copy()
        zeilen = [np.frombuffer(self.bin, dtype=dt, count=k, offset=start + r * schritt) for r in range(n)]
        return np.stack(zeilen) if zeilen else np.zeros((0, k), dtype=dt)

    def wert(self, i: int) -> np.ndarray:
        """Accessor als float64 (normalisierte Ganzzahlen auf 0..1)."""
        a = self.j["accessors"][i]
        arr = self.roh(i)
        if a.get("normalized") and arr.dtype.kind in "ui":
            return arr.astype(np.float64) / float(np.iinfo(arr.dtype).max)
        return arr.astype(np.float64)

    def accessor_neu(self, daten: np.ndarray, normalized: bool = False, minmax: bool = False) -> int:
        arr = np.ascontiguousarray(daten)
        if arr.ndim == 1:
            arr = arr.reshape(-1, 1)
        code = _CODE.get(arr.dtype.str.lstrip("<|="))
        if code is None:
            raise ValueError(f"Datentyp nicht erlaubt: {arr.dtype}")
        acc = {"componentType": code, "count": int(arr.shape[0]), "type": _TYPNAME[arr.shape[1]]}
        if normalized:
            acc["normalized"] = True
        if minmax and len(arr):
            acc["min"] = [float(v) if arr.dtype.kind == "f" else int(v) for v in arr.min(axis=0)]
            acc["max"] = [float(v) if arr.dtype.kind == "f" else int(v) for v in arr.max(axis=0)]
        self.j.setdefault("accessors", []).append(acc)
        i = len(self.j["accessors"]) - 1
        self._neu[i] = arr.astype(arr.dtype.newbyteorder("<"), copy=False)
        return i

    def bild_daten(self, i: int) -> bytes:
        """Bytes eines eingebetteten Bilds (images[i] mit bufferView)."""
        if i in self._bilder:
            return self._bilder[i]
        bv = self.j["bufferViews"][self.j["images"][i]["bufferView"]]
        start = bv.get("byteOffset", 0)
        return bytes(self.bin[start:start + bv["byteLength"]])

    def bild_neu(self, daten: bytes, mime: str = "image/png", name: str | None = None) -> int:
        """Bild einbetten (beim Speichern als eigene bufferView). Gibt den Index in ``images`` zurück."""
        bild = {"mimeType": mime}
        if name:
            bild["name"] = name
        self.j.setdefault("images", []).append(bild)
        i = len(self.j["images"]) - 1
        self._bilder[i] = bytes(daten)
        return i

    def _benutzte_accessoren(self) -> list[tuple[int, int | None]]:
        """(Accessor, bufferView-Ziel) in Reihenfolge der ersten Nutzung."""
        out: dict[int, int | None] = {}
        for m in self.j.get("meshes", []):
            for p in m.get("primitives", []):
                for a in p.get("attributes", {}).values():
                    out.setdefault(a, _VERTEX)
                if "indices" in p:
                    out.setdefault(p["indices"], _INDEX)
                for t in p.get("targets", []) or []:
                    for a in t.values():
                        out.setdefault(a, _VERTEX)
        for s in self.j.get("skins", []):
            if "inverseBindMatrices" in s:
                out.setdefault(s["inverseBindMatrices"], None)
        for an in self.j.get("animations", []):
            for s in an.get("samplers", []):
                out.setdefault(s["input"], None)
                out.setdefault(s["output"], None)
        return list(out.items())

    def bytes(self) -> bytes:
        """Kompakt neu packen: nur benutzte Accessoren, je Accessor eine bufferView."""
        alt = self.j.get("accessors", [])
        neu_acc, neu_bv, karte = [], [], {}
        puffer = bytearray()
        for i, ziel in self._benutzte_accessoren():
            arr = self.roh(i)
            a = dict(alt[i])
            a.pop("byteOffset", None)
            a.pop("sparse", None)
            _ausrichten(puffer, 4)
            bv = {"buffer": 0, "byteOffset": len(puffer), "byteLength": int(arr.nbytes)}
            if ziel:
                bv["target"] = ziel
            puffer.extend(arr.tobytes())
            neu_bv.append(bv)
            a["bufferView"] = len(neu_bv) - 1
            karte[i] = len(neu_acc)
            neu_acc.append(a)
        # eingebettete Bilder (images[].bufferView) mitnehmen
        bild_bv = {}
        for i, bild in enumerate(self.j.get("images", []) or []):
            if "bufferView" not in bild and i not in self._bilder:
                continue
            daten = self.bild_daten(i)
            _ausrichten(puffer, 4)
            neu_bv.append({"buffer": 0, "byteOffset": len(puffer), "byteLength": len(daten)})
            puffer.extend(daten)
            bild_bv[i] = len(neu_bv) - 1
        _ausrichten(puffer, 4)
        j = json.loads(json.dumps(self.j))
        for i, bv in bild_bv.items():
            j["images"][i]["bufferView"] = bv
            j["images"][i].pop("uri", None)
        for m in j.get("meshes", []):
            for p in m.get("primitives", []):
                p["attributes"] = {k: karte[v] for k, v in p.get("attributes", {}).items()}
                if "indices" in p:
                    p["indices"] = karte[p["indices"]]
                if p.get("targets"):
                    p["targets"] = [{k: karte[v] for k, v in t.items()} for t in p["targets"]]
        for s in j.get("skins", []):
            if "inverseBindMatrices" in s:
                s["inverseBindMatrices"] = karte[s["inverseBindMatrices"]]
        for an in j.get("animations", []):
            for s in an.get("samplers", []):
                s["input"] = karte[s["input"]]
                s["output"] = karte[s["output"]]
        j["accessors"] = neu_acc
        j["bufferViews"] = neu_bv
        j["buffers"] = [{"byteLength": len(puffer)}] if puffer else []
        if not puffer:
            j.pop("buffers")
        text = json.dumps(j, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        while len(text) % 4:
            text += b" "
        laenge = 12 + 8 + len(text) + (8 + len(puffer) if puffer else 0)
        out = bytearray(struct.pack("<III", 0x46546C67, 2, laenge))
        out += struct.pack("<II", len(text), 0x4E4F534A) + text
        if puffer:
            out += struct.pack("<II", len(puffer), 0x004E4942) + puffer
        return bytes(out)

    def speichern(self, pfad) -> Path:
        return d.schreiben(Path(pfad), self.bytes())

    # ---- Knoten ---------------------------------------------------------------------------------
    def pfade(self) -> dict[int, str]:
        """Knotenindex -> Pfad aus Namen ab der Szenenwurzel (wie „Rig/hips/spine“)."""
        nodes = self.j.get("nodes", [])
        eltern = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
        out = {}
        for i, n in enumerate(nodes):
            teile, k, tiefe = [], i, 0
            while k is not None and tiefe < 256:
                teile.append(nodes[k].get("name", f"node{k}"))
                k = eltern.get(k)
                tiefe += 1
            out[i] = "/".join(reversed(teile))
        return out

    def knoten_nach_pfad(self, pfad_oder_name: str) -> int:
        pf = self.pfade()
        for i, p in pf.items():
            if p == pfad_oder_name:
                return i
        treffer = [i for i, n in enumerate(self.j.get("nodes", [])) if n.get("name") == pfad_oder_name]
        if len(treffer) == 1:
            return treffer[0]
        raise KeyError(f"Knoten nicht gefunden oder mehrdeutig: {pfad_oder_name}")

    def gelenknamen(self, skin: int = 0) -> list[str]:
        nodes = self.j["nodes"]
        return [nodes[k].get("name", f"node{k}") for k in self.j["skins"][skin]["joints"]]

    def material_index(self, name: str) -> int:
        for i, m in enumerate(self.j.get("materials", [])):
            if m.get("name") == name:
                return i
        raise KeyError(f"Material nicht vorhanden: {name}")


# ---- Auszug ------------------------------------------------------------------------------------

def auszug(glb: Glb, behalten) -> Glb:
    """Nur die genannten Mesh-Knoten (Pfad oder Name) behalten; Knoten ohne Mesh bleiben alle.
    Unbenutzte Meshes und Materialien fallen weg, Indizes werden neu vergeben."""
    j = json.loads(json.dumps(glb.j))
    nodes = j.get("nodes", [])
    behalten_idx = {glb.knoten_nach_pfad(b) for b in behalten}
    weg = {i for i, n in enumerate(nodes) if "mesh" in n and i not in behalten_idx}
    # Kinder entfernter Mesh-Knoten wären sonst verwaist -> nicht erlaubt
    for i in weg:
        if nodes[i].get("children"):
            raise ValueError(f"Mesh-Knoten mit Kindern kann nicht entfernt werden: {nodes[i].get('name')}")
    karte, neu_nodes = {}, []
    for i, n in enumerate(nodes):
        if i not in weg:
            karte[i] = len(neu_nodes)
            neu_nodes.append(n)
    for n in neu_nodes:
        if "children" in n:
            n["children"] = [karte[c] for c in n["children"] if c in karte]
            if not n["children"]:
                n.pop("children")
    for s in j.get("scenes", []):
        s["nodes"] = [karte[c] for c in s.get("nodes", []) if c in karte]
    for s in j.get("skins", []):
        if any(k in weg for k in s["joints"]):
            raise ValueError("Ein Gelenk ist ein Mesh-Knoten und würde entfernt")
        s["joints"] = [karte[k] for k in s["joints"]]
        if "skeleton" in s:
            s["skeleton"] = karte[s["skeleton"]]
    for an in j.get("animations", []):
        kanaele, benutzt = [], []
        for c in an.get("channels", []):
            ziel = c.get("target", {}).get("node")
            if ziel is None or ziel in karte:
                if ziel is not None:
                    c["target"]["node"] = karte[ziel]
                kanaele.append(c)
                benutzt.append(c["sampler"])
        smap = {s: k for k, s in enumerate(sorted(set(benutzt)))}
        an["samplers"] = [an["samplers"][s] for s in sorted(smap)]
        for c in kanaele:
            c["sampler"] = smap[c["sampler"]]
        an["channels"] = kanaele
    # Meshes neu nummerieren
    mkarte, neu_meshes = {}, []
    for n in neu_nodes:
        if "mesh" in n:
            if n["mesh"] not in mkarte:
                mkarte[n["mesh"]] = len(neu_meshes)
                neu_meshes.append(j["meshes"][n["mesh"]])
            n["mesh"] = mkarte[n["mesh"]]
    j["meshes"] = neu_meshes
    j["nodes"] = neu_nodes
    _materialien_aufraeumen(j)
    neu = Glb(j, glb.bin)
    neu._neu = dict(glb._neu)
    return neu


def _materialien_aufraeumen(j: dict) -> None:
    mats = j.get("materials", [])
    benutzt = sorted({p["material"] for m in j.get("meshes", []) for p in m.get("primitives", []) if "material" in p})
    if not mats:
        return
    karte = {alt: k for k, alt in enumerate(benutzt)}
    j["materials"] = [mats[i] for i in benutzt]
    for m in j.get("meshes", []):
        for p in m.get("primitives", []):
            if "material" in p:
                p["material"] = karte[p["material"]]
    if not j["materials"]:
        j.pop("materials")


# ---- Gewichte ------------------------------------------------------------------------------

def gewichte_normal(joints: np.ndarray, weights: np.ndarray, max_einfluesse: int = 4,
                    schwelle: float = 1e-4) -> tuple[np.ndarray, np.ndarray]:
    """Beliebig viele Einflüsse je Vertex -> die stärksten ``max_einfluesse``, Summe 1, Rest 0.
    Vertices ganz ohne Gewicht bekommen Gelenk 0 mit Gewicht 1 (glTF verlangt Summe 1)."""
    j0 = np.asarray(joints, dtype=np.int64)
    w0 = np.asarray(weights, dtype=np.float64)
    # doppelte Gelenke je Vertex zusammenfassen
    dicht = np.zeros((len(j0), int(j0.max(initial=0)) + 1))
    np.add.at(dicht, (np.repeat(np.arange(len(j0)), j0.shape[1]), j0.reshape(-1)), w0.reshape(-1))
    j = np.tile(np.arange(dicht.shape[1]), (len(j0), 1))
    w = dicht
    w[w < schwelle] = 0.0
    ordnung = np.argsort(-w, axis=1, kind="stable")[:, :max_einfluesse]
    jo = np.take_along_axis(j, ordnung, axis=1)
    wo = np.take_along_axis(w, ordnung, axis=1)
    if wo.shape[1] < 4:
        pad = 4 - wo.shape[1]
        jo = np.pad(jo, ((0, 0), (0, pad)))
        wo = np.pad(wo, ((0, 0), (0, pad)))
    summe = wo.sum(axis=1)
    leer = summe <= 0
    wo[leer] = [1.0, 0.0, 0.0, 0.0]
    jo[leer, 0] = 0
    wo = wo / wo.sum(axis=1, keepdims=True)
    jo[wo == 0] = 0
    return jo, wo.astype(np.float32)


# ---- Mesh ersetzen ---------------------------------------------------------------------------

def mesh_ersetzen(glb: Glb, knoten: str, primitives: list[dict], gelenk_namen: list[str] | None = None) -> None:
    """Geometrie des Mesh-Knotens ``knoten`` ersetzen.

    ``primitives``: je Eintrag ``material`` (Name), ``positionen`` (n,3), ``indizes`` (m,3) und optional
    ``normalen`` (n,3), ``farben`` (n,3|4, 0..1), ``uv`` (n,2), ``gelenke`` (n,k) + ``gewichte`` (n,k).
    ``gelenke`` sind Indizes in ``gelenk_namen`` (z. B. Vertexgruppen aus Blender) oder, ohne Namen, direkt in
    ``skin.joints``. Gewichte werden auf vier Einflüsse begrenzt und normalisiert."""
    ki = glb.knoten_nach_pfad(knoten)
    node = glb.j["nodes"][ki]
    if "mesh" not in node:
        raise ValueError(f"Knoten hat kein Mesh: {knoten}")
    skin = node.get("skin")
    umrechnung = None
    if skin is not None and gelenk_namen is not None:
        reihenfolge = glb.gelenknamen(skin)
        fehlt = [n for n in gelenk_namen if n not in reihenfolge]
        umrechnung = np.array([reihenfolge.index(n) if n in reihenfolge else -1 for n in gelenk_namen] or [0])
    alt_mesh = glb.j["meshes"][node["mesh"]]
    neue = []
    for p in primitives:
        pos = np.asarray(p["positionen"], dtype=np.float32).reshape(-1, 3)
        idx = np.asarray(p["indizes"]).reshape(-1)
        if len(idx) and (idx.min() < 0 or idx.max() >= len(pos)):
            raise ValueError("Index außerhalb der Vertices")
        attr = {"POSITION": glb.accessor_neu(pos, minmax=True)}
        if p.get("normalen") is not None:
            nrm = np.asarray(p["normalen"], dtype=np.float64).reshape(-1, 3)
            laenge = np.linalg.norm(nrm, axis=1, keepdims=True)
            nrm = np.where(laenge > 1e-12, nrm / np.maximum(laenge, 1e-12), [0.0, 1.0, 0.0])
            attr["NORMAL"] = glb.accessor_neu(nrm.astype(np.float32))
        if p.get("uv") is not None:
            attr["TEXCOORD_0"] = glb.accessor_neu(np.asarray(p["uv"], dtype=np.float32).reshape(-1, 2))
        if p.get("farben") is not None:
            f = np.clip(np.asarray(p["farben"], dtype=np.float64), 0.0, 1.0)
            if f.shape[1] == 3:
                f = np.concatenate([f, np.ones((len(f), 1))], axis=1)
            attr["COLOR_0"] = glb.accessor_neu(np.round(f * 65535).astype(np.uint16), normalized=True)
        if skin is not None:
            if p.get("gelenke") is None:
                raise ValueError(f"{knoten}: Knoten ist geskinnt, Primitive ohne Gewichte")
            gj = np.asarray(p["gelenke"], dtype=np.int64)
            gw = np.asarray(p["gewichte"], dtype=np.float64)
            if umrechnung is not None:
                gw = np.where(umrechnung[gj] < 0, 0.0, gw)
                gj = np.maximum(umrechnung[gj], 0)
            gj, gw = gewichte_normal(gj, gw)
            n_gelenke = len(glb.j["skins"][skin]["joints"])
            if gj.max(initial=0) >= n_gelenke:
                raise ValueError("Gelenkindex außerhalb des Skins")
            typ = np.uint8 if n_gelenke <= 255 else np.uint16
            attr["JOINTS_0"] = glb.accessor_neu(gj.astype(typ))
            attr["WEIGHTS_0"] = glb.accessor_neu(gw.astype(np.float32))
        itype = np.uint16 if len(pos) < 65535 else np.uint32
        prim = {"attributes": attr, "indices": glb.accessor_neu(idx.astype(itype)),
                "material": glb.material_index(p["material"])}
        neue.append(prim)
    neu_mesh = {k: v for k, v in alt_mesh.items() if k != "primitives"}
    neu_mesh["primitives"] = neue
    # Mesh kann von mehreren Knoten benutzt werden -> eigenes Mesh anlegen
    glb.j["meshes"].append(neu_mesh)
    node["mesh"] = len(glb.j["meshes"]) - 1
    benutzt = {n["mesh"] for n in glb.j["nodes"] if "mesh" in n}
    if len(benutzt) != len(glb.j["meshes"]):
        karte, liste = {}, []
        for i, m in enumerate(glb.j["meshes"]):
            if i in benutzt:
                karte[i] = len(liste)
                liste.append(m)
        glb.j["meshes"] = liste
        for n in glb.j["nodes"]:
            if "mesh" in n:
                n["mesh"] = karte[n["mesh"]]


def mesh_daten(glb: Glb, knoten: str) -> list[dict]:
    """Primitives eines Mesh-Knotens als Arrays (Gegenstück zu ``mesh_ersetzen``; Gelenke = skin.joints-Index)."""
    node = glb.j["nodes"][glb.knoten_nach_pfad(knoten)]
    out = []
    mats = glb.j.get("materials", [])
    for p in glb.j["meshes"][node["mesh"]]["primitives"]:
        a = p["attributes"]
        e = {"material": mats[p["material"]]["name"] if "material" in p else None,
             "positionen": glb.wert(a["POSITION"]),
             "indizes": glb.roh(p["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in p
             else np.arange(glb.j["accessors"][a["POSITION"]]["count"]).reshape(-1, 3)}
        if "NORMAL" in a:
            e["normalen"] = glb.wert(a["NORMAL"])
        if "COLOR_0" in a:
            e["farben"] = glb.wert(a["COLOR_0"])
        if "TEXCOORD_0" in a:
            e["uv"] = glb.wert(a["TEXCOORD_0"])
        if "JOINTS_0" in a:
            e["gelenke"] = glb.roh(a["JOINTS_0"]).astype(np.int64)
            e["gewichte"] = glb.wert(a["WEIGHTS_0"])
        out.append(e)
    return out


# ---- Prüfen ----------------------------------------------------------------------------------

def _dauer(glb: Glb, an: dict) -> float:
    ende = 0.0
    for s in an.get("samplers", []):
        acc = glb.j["accessors"][s["input"]]
        if "max" in acc:
            ende = max(ende, float(acc["max"][0]))
        else:
            ende = max(ende, float(glb.wert(s["input"]).max(initial=0.0)))
    return ende


def pruefen(pfad_oder_glb, max_einfluesse: int = 4) -> dict:
    """Skinning-Bericht: Gelenke, je Mesh-Knoten Dreiecke/Surfaces/Einflüsse/Gewichtssummen, Clips mit Dauer."""
    glb = pfad_oder_glb if isinstance(pfad_oder_glb, Glb) else Glb.lesen(pfad_oder_glb)
    pf = glb.pfade()
    nodes = glb.j.get("nodes", [])
    mats = glb.j.get("materials", [])
    fehler: list[str] = []
    skins = []
    for s in glb.j.get("skins", []):
        skins.append({"name": s.get("name", ""), "gelenke": [pf[k] for k in s["joints"]]})
    meshes = []
    for i, n in enumerate(nodes):
        if "mesh" not in n:
            continue
        info = {"pfad": pf[i], "skin": n.get("skin"), "dreiecke": 0, "surfaces": 0, "materialien": [],
                "max_einfluesse": 0, "gewicht_min": None, "gewicht_max": None, "extras": n.get("extras", {})}
        for p in glb.j["meshes"][n["mesh"]].get("primitives", []):
            a = p["attributes"]
            nv = glb.j["accessors"][a["POSITION"]]["count"]
            ni = glb.j["accessors"][p["indices"]]["count"] if "indices" in p else nv
            info["dreiecke"] += ni // 3
            info["surfaces"] += 1
            if "material" in p:
                info["materialien"].append(mats[p["material"]].get("name", ""))
            if "JOINTS_0" in a and "WEIGHTS_0" in a:
                if "JOINTS_1" in a or "WEIGHTS_1" in a:
                    fehler.append(f"{pf[i]}: mehr als vier Einflüsse (JOINTS_1)")
                w = glb.wert(a["WEIGHTS_0"])
                jj = glb.roh(a["JOINTS_0"]).astype(np.int64)
                einfl = int((w > 1e-6).sum(axis=1).max(initial=0))
                info["max_einfluesse"] = max(info["max_einfluesse"], einfl)
                summe = w.sum(axis=1)
                lo, hi = float(summe.min(initial=1.0)), float(summe.max(initial=1.0))
                info["gewicht_min"] = lo if info["gewicht_min"] is None else min(info["gewicht_min"], lo)
                info["gewicht_max"] = hi if info["gewicht_max"] is None else max(info["gewicht_max"], hi)
                if n.get("skin") is not None:
                    ng = len(glb.j["skins"][n["skin"]]["joints"])
                    if jj.max(initial=0) >= ng:
                        fehler.append(f"{pf[i]}: Gelenkindex außerhalb des Skins")
            elif n.get("skin") is not None:
                fehler.append(f"{pf[i]}: Skin ohne JOINTS_0/WEIGHTS_0")
        if info["max_einfluesse"] > max_einfluesse:
            fehler.append(f"{pf[i]}: {info['max_einfluesse']} Einflüsse je Vertex (erlaubt {max_einfluesse})")
        if info["gewicht_min"] is not None and (info["gewicht_min"] < 0.99 or info["gewicht_max"] > 1.01):
            fehler.append(f"{pf[i]}: Gewichtssumme {info['gewicht_min']:.3f}–{info['gewicht_max']:.3f}")
        meshes.append(info)
    clips = {an.get("name", f"clip{k}"): round(_dauer(glb, an), 6)
             for k, an in enumerate(glb.j.get("animations", []))}
    return {"skins": skins, "gelenke": len(skins[0]["gelenke"]) if skins else 0, "meshes": meshes,
            "dreiecke": sum(m["dreiecke"] for m in meshes), "surfaces": sum(m["surfaces"] for m in meshes),
            "clips": clips, "knoten": [pf[i] for i in range(len(nodes))], "fehler": fehler, "ok": not fehler}


def rig_vergleich(a, b, toleranz: float = 1e-6, zusaetze_erlaubt: bool = False) -> list[str]:
    """Unterschiede am Rig zweier GLBs: Knoten ohne Mesh (Pfad, TRS, extras), Skin-Gelenke,
    inverse Bindematrizen, Clips (Namen, Kanäle, Zeiten, Werte). Leere Liste = gleich.

    ``zusaetze_erlaubt``: ``b`` darf zusätzliche Knoten ohne Mesh, hinten angehängte Skin-Gelenke (mit eigenen
    Bindematrizen), Kanäle nur für diese neuen Knoten und zusätzliche extras-Schlüssel haben. Alles, was es in
    ``a`` gibt, muss in ``b`` gleich sein."""
    ga = a if isinstance(a, Glb) else Glb.lesen(a)
    gb = b if isinstance(b, Glb) else Glb.lesen(b)
    pa, pb = ga.pfade(), gb.pfade()
    na = {pa[i]: n for i, n in enumerate(ga.j["nodes"]) if "mesh" not in n}
    nb = {pb[i]: n for i, n in enumerate(gb.j["nodes"]) if "mesh" not in n}
    diff = []
    for p in sorted(set(na) | set(nb)):
        if p not in na or p not in nb:
            if not (zusaetze_erlaubt and p not in na):
                diff.append(f"Knoten nur in {'b' if p not in na else 'a'}: {p}")
            continue
        for feld, std in (("translation", [0, 0, 0]), ("rotation", [0, 0, 0, 1]), ("scale", [1, 1, 1])):
            if not np.allclose(na[p].get(feld, std), nb[p].get(feld, std), atol=toleranz):
                diff.append(f"{p}: {feld} verschieden")
        ea, eb = na[p].get("extras", {}), nb[p].get("extras", {})
        if zusaetze_erlaubt:
            if any(k not in eb or eb[k] != v for k, v in ea.items()):
                diff.append(f"{p}: extras verschieden")
        elif ea != eb:
            diff.append(f"{p}: extras verschieden")
    sa, sb = ga.j.get("skins", []), gb.j.get("skins", [])
    if len(sa) != len(sb):
        diff.append(f"Anzahl Skins {len(sa)} != {len(sb)}")
    for k, (x, y) in enumerate(zip(sa, sb)):
        ja = [pa[i] for i in x["joints"]]
        jb = [pb[i] for i in y["joints"]]
        if zusaetze_erlaubt:
            jb = jb[:len(ja)]
        if ja != jb:
            diff.append(f"Skin {k}: Gelenkreihenfolge verschieden")
            continue
        if "inverseBindMatrices" in x and "inverseBindMatrices" in y:
            ma = ga.wert(x["inverseBindMatrices"])
            mb = gb.wert(y["inverseBindMatrices"])[:len(ma)]
            if ma.shape != mb.shape or not np.allclose(ma, mb, atol=toleranz):
                diff.append(f"Skin {k}: inverse Bindematrizen verschieden")
    ca = {an.get("name"): an for an in ga.j.get("animations", [])}
    cb = {an.get("name"): an for an in gb.j.get("animations", [])}
    if set(ca) != set(cb):
        diff.append(f"Clips verschieden: {sorted(ca)} / {sorted(cb)}")
    for name in sorted(set(ca) & set(cb)):
        def kanaele(g, an, pf):
            out = {}
            for c in an.get("channels", []):
                s = an["samplers"][c["sampler"]]
                out[(pf[c["target"]["node"]], c["target"]["path"])] = (
                    s.get("interpolation", "LINEAR"), g.wert(s["input"]), g.wert(s["output"]))
            return out
        ka, kb = kanaele(ga, ca[name], pa), kanaele(gb, cb[name], pb)
        if zusaetze_erlaubt:
            kb = {key: v for key, v in kb.items() if key in ka or key[0] in na}
        if set(ka) != set(kb):
            diff.append(f"Clip {name}: Kanäle verschieden")
            continue
        for key in ka:
            ia, ta, va = ka[key]
            ib, tb, vb = kb[key]
            if ia != ib or ta.shape != tb.shape or va.shape != vb.shape \
                    or not np.allclose(ta, tb, atol=toleranz) or not np.allclose(va, vb, atol=toleranz):
                diff.append(f"Clip {name}: {key[0]} {key[1]} verschieden")
    return diff


# ---- Zusätzliche Gelenke und Kanäle -------------------------------------------------------------

def _quat_matrix(q) -> np.ndarray:
    x, y, z, w = (float(v) for v in q)
    n = (x * x + y * y + z * z + w * w) ** 0.5 or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _lokal(n: dict) -> np.ndarray:
    if "matrix" in n:
        return np.array(n["matrix"], dtype=np.float64).reshape(4, 4).T
    m = np.eye(4)
    m[:3, :3] = _quat_matrix(n.get("rotation", [0, 0, 0, 1])) * np.array(n.get("scale", [1, 1, 1]), float)[None, :]
    m[:3, 3] = n.get("translation", [0, 0, 0])
    return m


def welt_matrizen(glb: Glb) -> dict[int, np.ndarray]:
    """Knotenindex -> 4×4-Weltmatrix der Ruhepose (Knoten-TRS, ohne Animation)."""
    nodes = glb.j.get("nodes", [])
    eltern = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    out: dict[int, np.ndarray] = {}

    def welt(i: int) -> np.ndarray:
        if i not in out:
            p = eltern.get(i)
            out[i] = _lokal(nodes[i]) if p is None else welt(p) @ _lokal(nodes[i])
        return out[i]

    for i in range(len(nodes)):
        welt(i)
    return out


def gelenke_anhaengen(glb: Glb, gelenke: list[dict], skin: int = 0) -> list[int]:
    """Neue Gelenk-Knoten anlegen und hinten an ``skin.joints`` anhängen.

    ``gelenke``: je Eintrag ``name``, ``eltern`` (Name eines vorhandenen oder vorher in der Liste angelegten
    Knotens), optional ``translation``, ``rotation``, ``scale``, ``extras``. Bestehende Knoten behalten Index,
    TRS und Reihenfolge im Skin; die inversen Bindematrizen der alten Gelenke bleiben unverändert, die neuen
    werden aus der Ruhepose berechnet. Rückgabe: Indizes der neuen Knoten."""
    nodes = glb.j["nodes"]
    s = glb.j["skins"][skin]
    namen = {n.get("name") for n in nodes}
    neu_idx = []
    for g in gelenke:
        if not g.get("name") or g["name"] in namen:
            raise ValueError(f"Gelenkname fehlt oder ist schon vergeben: {g.get('name')}")
        eltern = glb.knoten_nach_pfad(g["eltern"])
        if "mesh" in nodes[eltern]:
            raise ValueError(f"Elternknoten hat ein Mesh: {g['eltern']}")
        n = {"name": g["name"]}
        for feld in ("translation", "rotation", "scale"):
            if g.get(feld) is not None:
                n[feld] = [float(v) for v in g[feld]]
        if g.get("extras"):
            n["extras"] = g["extras"]
        nodes.append(n)
        k = len(nodes) - 1
        nodes[eltern].setdefault("children", []).append(k)
        namen.add(g["name"])
        neu_idx.append(k)
    welt = welt_matrizen(glb)
    n_alt = len(s["joints"])
    if "inverseBindMatrices" in s:
        alt = glb.roh(s["inverseBindMatrices"]).astype(np.float32).reshape(n_alt, 16)
    else:
        alt = np.tile(np.eye(4, dtype=np.float32).reshape(1, 16), (n_alt, 1))
    # glTF speichert spaltenweise: Matrix transponiert flach ablegen
    zusatz = np.stack([np.linalg.inv(welt[k]).T.reshape(16) for k in neu_idx]).astype(np.float32)
    s["joints"] = list(s["joints"]) + neu_idx
    s["inverseBindMatrices"] = glb.accessor_neu(np.concatenate([alt, zusatz], axis=0))
    return neu_idx


def kanal_setzen(glb: Glb, clip: str, knoten: str, pfad: str, zeiten, werte, interpolation: str = "LINEAR") -> None:
    """Animationskanal (``translation``/``rotation``/``scale``) eines Knotens in Clip ``clip`` schreiben.
    Ein vorhandener Kanal desselben Ziels wird ersetzt, alle anderen Kanäle bleiben unberührt."""
    if pfad not in ("translation", "rotation", "scale"):
        raise ValueError(f"Pfad nicht unterstützt: {pfad}")
    an = next((a for a in glb.j.get("animations", []) if a.get("name") == clip), None)
    if an is None:
        raise KeyError(f"Clip nicht vorhanden: {clip}")
    t = np.asarray(zeiten, dtype=np.float32).reshape(-1)
    v = np.asarray(werte, dtype=np.float32).reshape(len(t), -1)
    if v.shape[1] != (4 if pfad == "rotation" else 3):
        raise ValueError("Wertebreite passt nicht zum Pfad")
    if len(t) > 1 and np.any(np.diff(t) <= 0):
        raise ValueError("Zeiten müssen streng steigen")
    ki = glb.knoten_nach_pfad(knoten)
    sampler = {"input": glb.accessor_neu(t, minmax=True), "output": glb.accessor_neu(v),
               "interpolation": interpolation}
    for c in an["channels"]:
        if c["target"].get("node") == ki and c["target"].get("path") == pfad:
            if sum(1 for x in an["channels"] if x["sampler"] == c["sampler"]) == 1:
                an["samplers"][c["sampler"]] = sampler
                return
            # Sampler wird mit anderen Kanälen geteilt -> eigenen anlegen
            an["samplers"].append(sampler)
            c["sampler"] = len(an["samplers"]) - 1
            return
    an["samplers"].append(sampler)
    an["channels"].append({"sampler": len(an["samplers"]) - 1, "target": {"node": ki, "path": pfad}})
