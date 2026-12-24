"""GLB-Geometrie mit Vertexfarben lesen (numpy, ohne trimesh) und die Farbe an einer Stelle des Modells finden.

Gebraucht für „Diese Fläche = …“ in der 3D-Ansicht: Der Viewer meldet einen Punkt in Modellkoordinaten
(dieselben wie in der GLB nach Anwenden der Knoten-Transformationen), hier wird die nächste Dreiecksfläche gesucht
und ihre mittlere Farbe (wie sie auch die Zuordnung sieht) als sRGB-Hex zurückgegeben."""
from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

from core.dienste import glb as glb_info

_TYP = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_ANZ = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def _chunks(pfad: Path) -> tuple[dict, bytes]:
    roh = Path(pfad).read_bytes()
    j, bin_ = None, b""
    pos = 12
    while pos + 8 <= len(roh):
        laenge, typ = struct.unpack_from("<II", roh, pos)
        daten = roh[pos + 8: pos + 8 + laenge]
        if typ == 0x4E4F534A:
            j = json.loads(daten.decode("utf-8"))
        elif typ == 0x004E4942 and not bin_:
            bin_ = daten
        pos += 8 + laenge
    if j is None:
        raise ValueError("Keine GLB-Datei")
    return j, bin_


def _accessor(j: dict, bin_: bytes, i: int) -> np.ndarray:
    a = j["accessors"][i]
    n, k = a["count"], _ANZ[a["type"]]
    dt = np.dtype(_TYP[a["componentType"]]).newbyteorder("<")
    if "bufferView" not in a:
        return np.zeros((n, k), dtype=dt)
    bv = j["bufferViews"][a["bufferView"]]
    start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    schritt = bv.get("byteStride") or dt.itemsize * k
    if schritt == dt.itemsize * k:
        arr = np.frombuffer(bin_, dtype=dt, count=n * k, offset=start).reshape(n, k)
    else:
        puffer = np.frombuffer(bin_, dtype=np.uint8, offset=start)
        arr = np.stack([np.frombuffer(puffer[r * schritt: r * schritt + dt.itemsize * k].tobytes(), dtype=dt) for r in range(n)])
    if a.get("normalized") and dt.kind in "ui":
        arr = arr.astype(np.float64) / float(np.iinfo(dt).max)
    return arr


def _welt(j: dict, regeln: list[dict] | None = None) -> list[tuple[int, np.ndarray]]:
    """(Mesh-Index, 4x4-Matrix) je Knoten mit Mesh, Szene von der Wurzel her."""
    nodes = j.get("nodes", [])
    ident = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    out: list[tuple[int, list[float]]] = []

    def gehe(i, eltern, tiefe=0):
        if tiefe > 64 or i >= len(nodes) or glb_info.ausgeblendet(nodes[i], regeln):
            return
        m = glb_info._mul(eltern, glb_info._matrix(nodes[i]))
        if "mesh" in nodes[i]:
            out.append((nodes[i]["mesh"], m))
        for k in nodes[i].get("children", []):
            gehe(k, m, tiefe + 1)

    if nodes:
        szenen = j.get("scenes", [])
        wurzeln = szenen[j.get("scene", 0)].get("nodes", []) if szenen else []
        if not wurzeln:
            kinder = {c for n in nodes for c in n.get("children", [])}
            wurzeln = [i for i in range(len(nodes)) if i not in kinder]
        for w in wurzeln:
            gehe(w, ident)
    if not out:
        out = [(i, ident) for i in range(len(j.get("meshes", [])))]
    return [(mi, np.array(m, dtype=np.float64).reshape(4, 4).T) for mi, m in out]   # glTF: spaltenweise


def dreiecke_mit_farben(pfad) -> tuple[np.ndarray, np.ndarray | None]:
    """(Eckpunkte (n, 3, 3) in Weltkoordinaten, Farben (n, 3, 3) linear oder None ohne COLOR_0)."""
    j, bin_ = _chunks(Path(pfad))
    tris, cols = [], []
    hat_farbe = True
    from core.dienste import kennzeichen
    for mi, M in _welt(j, kennzeichen.regeln(pfad)):
        for prim in j["meshes"][mi].get("primitives", []):
            if prim.get("mode", 4) != 4:
                continue
            pos = _accessor(j, bin_, prim["attributes"]["POSITION"]).astype(np.float64)
            pos = pos @ M[:3, :3].T + M[:3, 3]
            idx = (_accessor(j, bin_, prim["indices"]).reshape(-1).astype(np.int64) if "indices" in prim
                   else np.arange(len(pos)))
            idx = idx[: len(idx) // 3 * 3].reshape(-1, 3)
            tris.append(pos[idx])
            if "COLOR_0" in prim["attributes"]:
                c = _accessor(j, bin_, prim["attributes"]["COLOR_0"]).astype(np.float64)[:, :3]
                cols.append(c[idx])
            else:
                hat_farbe = False
    if not tris:
        raise ValueError("Keine Dreiecke in der GLB.")
    return np.concatenate(tris), (np.concatenate(cols) if hat_farbe and cols else None)


def _naechstes_dreieck(tris: np.ndarray, p: np.ndarray, kandidaten: int = 64) -> int:
    """Index des Dreiecks mit dem kleinsten Abstand zu p (Vorauswahl über Schwerpunkte, dann Fußpunkt im Dreieck)."""
    mitte = tris.mean(1)
    k = min(kandidaten, len(tris))
    vor = np.argpartition(np.linalg.norm(mitte - p, axis=1), k - 1)[:k]
    a, b, c = tris[vor, 0], tris[vor, 1], tris[vor, 2]
    n = np.cross(b - a, c - a)
    nn = np.maximum(np.einsum("ij,ij->i", n, n), 1e-30)
    fuss = p - n * (np.einsum("ij,ij->i", p - a, n) / nn)[:, None]
    # Schwerpunktkoordinaten des Fußpunkts, außerhalb auf das Dreieck zurückgeschnitten
    w = np.stack([np.einsum("ij,ij->i", np.cross(c - b, fuss - b), n) / nn,
                  np.einsum("ij,ij->i", np.cross(a - c, fuss - c), n) / nn,
                  np.einsum("ij,ij->i", np.cross(b - a, fuss - a), n) / nn], axis=1)
    w = np.clip(w, 0, None)
    w /= np.maximum(w.sum(1, keepdims=True), 1e-30)
    q = w[:, 0:1] * a + w[:, 1:2] * b + w[:, 2:3] * c
    return int(vor[int(np.argmin(np.linalg.norm(q - p, axis=1)))])


def farbe_am_punkt(pfad, punkt) -> str:
    """sRGB-Hex (mittlere Eckfarbe) des Dreiecks, das `punkt` am nächsten liegt."""
    from werkzeuge.blender import _farben as fb
    tris, cols = dreiecke_mit_farben(pfad)
    if cols is None:
        raise ValueError("Die Quelle hat keine Vertexfarben – die Farbe der Fläche lässt sich nicht lesen.")
    i = _naechstes_dreieck(tris, np.asarray(punkt, dtype=np.float64).reshape(3))
    return fb.srgb_zu_hex(fb.linear_zu_srgb(cols[i].mean(0)))
