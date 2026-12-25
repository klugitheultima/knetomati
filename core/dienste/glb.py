"""GLB (glTF-Binär) lesen, nur Standardbibliothek."""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path

_MAGIC = 0x46546C67  # "glTF"
_JSON = 0x4E4F534A


def _json_chunk(pfad: Path) -> dict:
    with open(pfad, "rb") as f:
        kopf = f.read(12)
        if len(kopf) < 12:
            raise ValueError("Keine GLB-Datei (zu kurz)")
        magic, version, _laenge = struct.unpack("<III", kopf)
        if magic != _MAGIC:
            raise ValueError("Keine GLB-Datei (Kennung fehlt)")
        if version != 2:
            raise ValueError(f"GLB-Version {version} nicht unterstützt")
        while True:
            ch = f.read(8)
            if len(ch) < 8:
                raise ValueError("GLB ohne JSON-Abschnitt")
            laenge, typ = struct.unpack("<II", ch)
            if typ == _JSON:
                return json.loads(f.read(laenge).decode("utf-8"))
            f.seek(laenge, 1)


def _matrix(knoten: dict) -> list[float]:
    """Spaltenweise 4x4 (glTF) aus matrix oder TRS."""
    if "matrix" in knoten:
        return list(knoten["matrix"])
    tx, ty, tz = knoten.get("translation", (0, 0, 0))
    qx, qy, qz, qw = knoten.get("rotation", (0, 0, 0, 1))
    sx, sy, sz = knoten.get("scale", (1, 1, 1))
    xx, yy, zz = qx * qx, qy * qy, qz * qz
    xy, xz, yz = qx * qy, qx * qz, qy * qz
    wx, wy, wz = qw * qx, qw * qy, qw * qz
    return [
        (1 - 2 * (yy + zz)) * sx, (2 * (xy + wz)) * sx, (2 * (xz - wy)) * sx, 0,
        (2 * (xy - wz)) * sy, (1 - 2 * (xx + zz)) * sy, (2 * (yz + wx)) * sy, 0,
        (2 * (xz + wy)) * sz, (2 * (yz - wx)) * sz, (1 - 2 * (xx + yy)) * sz, 0,
        tx, ty, tz, 1,
    ]


def _mul(a: list[float], b: list[float]) -> list[float]:
    """a * b (beide spaltenweise)."""
    return [sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4)]


def _punkt(m: list[float], p) -> tuple[float, float, float]:
    x, y, z = p
    return (m[0] * x + m[4] * y + m[8] * z + m[12],
            m[1] * x + m[5] * y + m[9] * z + m[13],
            m[2] * x + m[6] * y + m[10] * z + m[14])


# Godot-Importsuffixe für reine Kollisions-/Hilfsknoten: zählen nicht als sichtbare Geometrie
_NUR_KOLLISION = ("-colonly", "-convcolonly", "-noimp", "-occonly", "-navmesh",
                  "_colonly", "_convcolonly", "_noimp", "_occonly", "_navmesh")


def nur_kollision(name: str) -> bool:
    """True für Knoten, die Godot nicht als Mesh importiert (z. B. „Tuer_Kollision-convcolonly“)."""
    return (name or "").lower().endswith(_NUR_KOLLISION)


def ausgeblendet(knoten: dict, regeln: list[dict] | None = None) -> bool:
    """True für Knoten mit ``KHR_node_visibility.visible = false`` (z. B. eine getrennt schaltbare Zerstört-Fassung)
    und – mit ``regeln`` (Regelsatz des Projekts, ``kennzeichen.regeln(pfad)``) – für Knoten, die nach einer
    Projektkonvention nur in einem eigenen Zustand sichtbar sind (siehe core/dienste/kennzeichen.py).
    Das gilt auch für alle Kinder; solche Knoten zählen nicht zur sichtbaren Geometrie."""
    ext = (knoten or {}).get("extensions") or {}
    sicht = ext.get("KHR_node_visibility")
    if isinstance(sicht, dict) and sicht.get("visible", True) is False:
        return True
    from core.dienste import kennzeichen
    return kennzeichen.verborgen(knoten, regeln)


def _dreiecke_prim(j: dict, prim: dict) -> int:
    modus = prim.get("mode", 4)
    if "indices" in prim:
        n = j["accessors"][prim["indices"]]["count"]
    else:
        n = j["accessors"][prim["attributes"]["POSITION"]]["count"]
    if modus == 4:
        return n // 3
    if modus in (5, 6):
        return max(n - 2, 0)
    return 0  # Punkte/Linien


def _schraeg(m: list[float]) -> bool:
    """True, wenn die 3x3-Drehung der Matrix keine reine Achsvertauschung/Spiegelung ist (Box der Ecken ungenau)."""
    for c in range(3):
        spalte = [abs(m[c * 4 + r]) for r in range(3)]
        groesste = max(spalte)
        if sum(1 for v in spalte if v > 1e-6 * max(groesste, 1e-12)) > 1:
            return True
    return False


def info(pfad, sichtbar: set[int] | None = None) -> dict:
    """{dreiecke, vertices, materialien, bbox_min, bbox_max, masse} aus GLB-JSON und Accessoren.

    ``sichtbar``: Knotenindizes, die gezählt werden (z. B. ein Zustand aus kennzeichen.zustaende); None = alle nicht
    ausgeblendeten Knoten (Grundzustand)."""
    j = _json_chunk(Path(pfad))
    meshes = j.get("meshes", [])
    nodes = j.get("nodes", [])
    from core.dienste import kennzeichen
    regeln = kennzeichen.regeln(pfad) if sichtbar is None else None

    # Instanzen: (mesh, Matrix) über die Szene
    instanzen: list[tuple[int, list[float]]] = []
    ident = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]

    def gehe(i: int, eltern: list[float], tiefe=0):
        if tiefe > 64 or i >= len(nodes):
            return
        n = nodes[i]
        if sichtbar is None and ausgeblendet(n, regeln):
            return
        m = _mul(eltern, _matrix(n))
        if "mesh" in n and not nur_kollision(n.get("name", "")) and (sichtbar is None or i in sichtbar):
            instanzen.append((n["mesh"], m))
        for kind in n.get("children", []):
            gehe(kind, m, tiefe + 1)

    if nodes:
        szenen = j.get("scenes", [])
        wurzeln = szenen[j.get("scene", 0)].get("nodes", []) if szenen else []
        if not wurzeln:
            kinder = {c for n in nodes for c in n.get("children", [])}
            wurzeln = [i for i in range(len(nodes)) if i not in kinder]
        for w in wurzeln:
            gehe(w, ident)
    if not instanzen and sichtbar is None:
        instanzen = [(i, ident) for i in range(len(meshes))]

    dreiecke = vertices = 0
    surfaces = 0   # Godot: je Mesh-Instanz und Material eine Surface (= glTF-Primitive)
    binaer: list = []   # BIN-Chunk, nur bei schräg gedrehten Knoten gelesen
    mn = [math.inf] * 3
    mx = [-math.inf] * 3
    for mesh_i, m in instanzen:
        if mesh_i >= len(meshes):
            continue
        for prim in meshes[mesh_i].get("primitives", []):
            dreiecke += _dreiecke_prim(j, prim)
            surfaces += 1
            pos = prim.get("attributes", {}).get("POSITION")
            if pos is None:
                continue
            acc = j["accessors"][pos]
            vertices += acc["count"]
            if _schraeg(m) and "bufferView" in acc:
                # gedrehter Knoten (z. B. Arm in Ruhepose): Box der Eckpunkte wäre zu groß -> echte Punkte
                if not binaer:
                    from core.dienste import glb_geometrie
                    binaer.append(glb_geometrie._chunks(Path(pfad))[1])
                import numpy as np
                from core.dienste import glb_geometrie
                q = glb_geometrie._accessor(j, binaer[0], pos)[:, :3].astype(np.float64)
                if len(q):
                    w = q @ np.array(m, dtype=np.float64).reshape(4, 4)[:3, :3] + np.array(m[12:15], dtype=np.float64)
                    for a in range(3):
                        mn[a] = min(mn[a], float(w[:, a].min()))
                        mx[a] = max(mx[a], float(w[:, a].max()))
            elif "min" in acc and "max" in acc:
                lo, hi = acc["min"], acc["max"]
                for ix in (0, 1):
                    for iy in (0, 1):
                        for iz in (0, 1):
                            p = _punkt(m, ((hi if ix else lo)[0], (hi if iy else lo)[1], (hi if iz else lo)[2]))
                            for a in range(3):
                                mn[a] = min(mn[a], p[a])
                                mx[a] = max(mx[a], p[a])
    if mn[0] == math.inf:
        mn, mx = [0.0] * 3, [0.0] * 3
    materialien = [m.get("name", f"Material_{i}") for i, m in enumerate(j.get("materials", []))]
    return {
        "dreiecke": dreiecke,
        "surfaces": surfaces,
        "vertices": vertices,
        "materialien": materialien,
        "bbox_min": [round(v, 6) for v in mn],
        "bbox_max": [round(v, 6) for v in mx],
        "masse": [round(mx[a] - mn[a], 6) for a in range(3)],
    }


DACH_MUSTER = r"^roof(?:[_.\-\s]?\d+|[_.\-].*)?$"


def dach_knoten(pfad) -> list[str]:
    """Namen der Dach-Knoten (``Roof``, ``Roof_1``, ``roof.001`` …) – für „Dach ausblenden“ in der Ego-Kamera. Leer bei Fehlern."""
    import re
    try:
        j = _json_chunk(Path(pfad))
    except Exception:  # noqa: BLE001 – keine Datei / kein GLB: einfach kein Dach
        return []
    return [n["name"] for n in j.get("nodes", []) if isinstance(n.get("name"), str) and re.match(DACH_MUSTER, n["name"], re.I)]
