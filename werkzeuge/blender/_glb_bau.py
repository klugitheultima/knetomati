"""Kleine GLB-Werkstatt ohne bpy (Standardbibliothek, numpy nur für Matrizen): lesen, schreiben, Knotenpfade,
Netze aus einer anderen GLB übernehmen (Materialien nach Namen zusammengeführt), Knoten entfernen und
ungenutzte Daten aufräumen. Gebraucht von schaden.py (Zustandsknoten an eine bestehende GLB hängen, ohne deren
Knoten, extras, Clips oder Materialien anzufassen) und von core/dienste/schaden.py (Prüfen, Vorschau-Kopien)."""
from __future__ import annotations

import copy
import json
import struct
from pathlib import Path

import numpy as np

SICHTBARKEIT = "KHR_node_visibility"


# ---------------------------------------------------------------------------------------------------------------------
# Lesen / Schreiben

def lesen(pfad) -> tuple[dict, bytearray]:
    roh = Path(pfad).read_bytes()
    if roh[:4] != b"glTF":
        raise ValueError(f"Keine GLB-Datei: {pfad}")
    j, bin_ = None, bytearray()
    pos = 12
    while pos + 8 <= len(roh):
        laenge, typ = struct.unpack_from("<II", roh, pos)
        daten = roh[pos + 8: pos + 8 + laenge]
        if typ == 0x4E4F534A:
            j = json.loads(daten.decode("utf-8"))
        elif typ == 0x004E4942 and not bin_:
            bin_ = bytearray(daten)
        pos += 8 + laenge
    if j is None:
        raise ValueError(f"GLB ohne JSON: {pfad}")
    return j, bin_


def schreiben(pfad, j: dict, bin_: bytes) -> Path:
    bin_ = bytes(bin_) + b"\0" * (-len(bin_) % 4)
    if j.get("buffers"):
        j["buffers"][0]["byteLength"] = len(bin_)
        j["buffers"][0].pop("uri", None)
    elif bin_:
        j["buffers"] = [{"byteLength": len(bin_)}]
    jb = json.dumps(j, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    jb += b" " * (-len(jb) % 4)
    teile = [struct.pack("<I4s", len(jb), b"JSON"), jb]
    if bin_:
        teile += [struct.pack("<I4s", len(bin_), b"BIN\0"), bin_]
    rumpf = b"".join(teile)
    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(rumpf)) + rumpf)
    return pfad


# ---------------------------------------------------------------------------------------------------------------------
# Knoten

def eltern(j: dict) -> dict[int, int]:
    return {c: i for i, n in enumerate(j.get("nodes", [])) for c in n.get("children", [])}


def wurzeln(j: dict) -> list[int]:
    szenen = j.get("scenes", [])
    if szenen:
        return list(szenen[j.get("scene", 0) if j.get("scene", 0) < len(szenen) else 0].get("nodes", []))
    e = eltern(j)
    return [i for i in range(len(j.get("nodes", []))) if i not in e]


def pfade(j: dict) -> dict[str, int]:
    """„A/B/C“ → Knotenindex (Namen von der Wurzel her, wie freilauf._pfade)."""
    nodes = j.get("nodes", [])
    e = eltern(j)
    out = {}
    for i in range(len(nodes)):
        k, n = [], i
        while True:
            k.append(nodes[n].get("name", f"node{n}"))
            if n not in e:
                break
            n = e[n]
        out["/".join(reversed(k))] = i
    return out


def pfad_von(j: dict, i: int) -> str:
    return next(p for p, k in pfade(j).items() if k == i)


def suchen(j: dict, name: str) -> int:
    ps = pfade(j)
    name = name.strip("/")
    if name in ps:
        return ps[name]
    treffer = [i for p, i in ps.items() if p.endswith("/" + name)]
    if len(treffer) == 1:
        return treffer[0]
    if not treffer:
        raise ValueError(f"Knoten „{name}“ nicht gefunden")
    raise ValueError(f"Knoten „{name}“ ist nicht eindeutig, bitte den ganzen Pfad angeben")


def lokal(n: dict) -> np.ndarray:
    """4×4 (Zeilen-Spalten wie üblich, Spaltenvektoren) aus matrix oder TRS."""
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    tx, ty, tz = n.get("translation", (0, 0, 0))
    qx, qy, qz, qw = n.get("rotation", (0, 0, 0, 1))
    sx, sy, sz = n.get("scale", (1, 1, 1))
    R = np.array([[1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
                  [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
                  [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)]])
    M = np.eye(4)
    M[:3, :3] = R * np.array([sx, sy, sz])
    M[:3, 3] = (tx, ty, tz)
    return M


def welt(j: dict) -> dict[int, np.ndarray]:
    nodes = j.get("nodes", [])
    out: dict[int, np.ndarray] = {}

    def gehe(i, m, tiefe=0):
        if tiefe > 64 or i >= len(nodes) or i in out:
            return
        out[i] = m @ lokal(nodes[i])
        for c in nodes[i].get("children", []):
            gehe(c, out[i], tiefe + 1)
    for w in wurzeln(j):
        gehe(w, np.eye(4))
    for i in range(len(nodes)):         # Knoten außerhalb der Szene
        if i not in out:
            gehe(i, np.eye(4))
    return out


def unterbaum(j: dict, i: int) -> list[int]:
    nodes = j.get("nodes", [])
    out, stapel = [], [i]
    while stapel:
        k = stapel.pop()
        out.append(k)
        stapel += nodes[k].get("children", [])
    return out


def ausgeblendet(n: dict) -> bool:
    s = ((n or {}).get("extensions") or {}).get(SICHTBARKEIT)
    return isinstance(s, dict) and s.get("visible", True) is False


def sichtbarkeit_setzen(j: dict, i: int, sichtbar: bool) -> None:
    n = j["nodes"][i]
    ext = n.setdefault("extensions", {})
    if sichtbar:
        ext.pop(SICHTBARKEIT, None)
        if not ext:
            n.pop("extensions", None)
    else:
        ext[SICHTBARKEIT] = {"visible": False}
        used = j.setdefault("extensionsUsed", [])
        if SICHTBARKEIT not in used:
            used.append(SICHTBARKEIT)


def knoten_anhaengen(j: dict, knoten: dict, eltern_index: int | None) -> int:
    """Knoten anlegen und unter ``eltern_index`` hängen (None = Szenenwurzel)."""
    nodes = j.setdefault("nodes", [])
    nodes.append(knoten)
    i = len(nodes) - 1
    if eltern_index is None:
        szenen = j.setdefault("scenes", [{"nodes": []}])
        szenen[j.get("scene", 0) if j.get("scene", 0) < len(szenen) else 0].setdefault("nodes", []).append(i)
        j.setdefault("scene", 0)
    else:
        nodes[eltern_index].setdefault("children", []).append(i)
    return i


# ---------------------------------------------------------------------------------------------------------------------
# Netze aus einer anderen GLB übernehmen

def _view_kopieren(ziel_j, ziel_bin: bytearray, quell_j, quell_bin, vi: int, cache: dict) -> int:
    if vi in cache:
        return cache[vi]
    bv = dict(quell_j["bufferViews"][vi])
    start = bv.get("byteOffset", 0)
    daten = bytes(quell_bin[start: start + bv["byteLength"]])
    while len(ziel_bin) % 4:
        ziel_bin += b"\0"
    bv["byteOffset"] = len(ziel_bin)
    bv["buffer"] = 0
    ziel_bin += daten
    ziel_j.setdefault("bufferViews", []).append(bv)
    cache[vi] = len(ziel_j["bufferViews"]) - 1
    return cache[vi]


def _accessor_kopieren(ziel_j, ziel_bin, quell_j, quell_bin, ai: int, cache: dict) -> int:
    key = ("a", ai)
    if key in cache:
        return cache[key]
    a = copy.deepcopy(quell_j["accessors"][ai])
    if "bufferView" in a:
        a["bufferView"] = _view_kopieren(ziel_j, ziel_bin, quell_j, quell_bin, a["bufferView"], cache)
    if "sparse" in a:
        for t in ("indices", "values"):
            a["sparse"][t]["bufferView"] = _view_kopieren(ziel_j, ziel_bin, quell_j, quell_bin,
                                                          a["sparse"][t]["bufferView"], cache)
    ziel_j.setdefault("accessors", []).append(a)
    cache[key] = len(ziel_j["accessors"]) - 1
    return cache[key]


def _textur_kopieren(ziel_j, ziel_bin, quell_j, quell_bin, ti: int, cache: dict) -> int:
    key = ("t", ti)
    if key in cache:
        return cache[key]
    t = copy.deepcopy(quell_j["textures"][ti])
    if "source" in t:
        img = copy.deepcopy(quell_j["images"][t["source"]])
        if "bufferView" in img:
            img["bufferView"] = _view_kopieren(ziel_j, ziel_bin, quell_j, quell_bin, img["bufferView"], cache)
        ziel_j.setdefault("images", []).append(img)
        t["source"] = len(ziel_j["images"]) - 1
    if "sampler" in t:
        ziel_j.setdefault("samplers", []).append(copy.deepcopy(quell_j["samplers"][t["sampler"]]))
        t["sampler"] = len(ziel_j["samplers"]) - 1
    ziel_j.setdefault("textures", []).append(t)
    cache[key] = len(ziel_j["textures"]) - 1
    return cache[key]


def _material_zuordnen(ziel_j, ziel_bin, quell_j, quell_bin, mi: int, cache: dict, neu_extras: dict | None) -> int:
    """Gleichnamiges Material der Ziel-GLB benutzen; sonst kopieren (mit Texturen)."""
    key = ("m", mi)
    if key in cache:
        return cache[key]
    m = quell_j["materials"][mi]
    name = m.get("name")
    for k, zm in enumerate(ziel_j.get("materials", [])):
        if name and zm.get("name") == name:
            cache[key] = k
            return k
    neu = copy.deepcopy(m)

    def textur_felder(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if isinstance(v, dict) and "index" in v and k.lower().endswith("texture"):
                    v["index"] = _textur_kopieren(ziel_j, ziel_bin, quell_j, quell_bin, v["index"], cache)
                else:
                    textur_felder(v)
        elif isinstance(o, list):
            for v in o:
                textur_felder(v)
    textur_felder(neu)
    if neu_extras and name in neu_extras:
        neu.setdefault("extras", {}).update(neu_extras[name])
    ziel_j.setdefault("materials", []).append(neu)
    for ext in (neu.get("extensions") or {}):
        used = ziel_j.setdefault("extensionsUsed", [])
        if ext not in used:
            used.append(ext)
    cache[key] = len(ziel_j["materials"]) - 1
    return cache[key]


def netz_uebernehmen(ziel_j: dict, ziel_bin: bytearray, quell_j: dict, quell_bin, mesh_index: int, cache: dict,
                     name: str | None = None, material_extras: dict | None = None) -> int:
    """Mesh ``mesh_index`` der Quelle samt Daten in die Ziel-GLB kopieren; gibt den neuen Mesh-Index zurück."""
    m = copy.deepcopy(quell_j["meshes"][mesh_index])
    for p in m.get("primitives", []):
        p["attributes"] = {k: _accessor_kopieren(ziel_j, ziel_bin, quell_j, quell_bin, v, cache)
                           for k, v in p["attributes"].items()}
        if "indices" in p:
            p["indices"] = _accessor_kopieren(ziel_j, ziel_bin, quell_j, quell_bin, p["indices"], cache)
        if "material" in p:
            p["material"] = _material_zuordnen(ziel_j, ziel_bin, quell_j, quell_bin, p["material"], cache, material_extras)
        for t in p.get("targets", []) or []:
            for k in list(t):
                t[k] = _accessor_kopieren(ziel_j, ziel_bin, quell_j, quell_bin, t[k], cache)
    if name:
        m["name"] = name
    ziel_j.setdefault("meshes", []).append(m)
    return len(ziel_j["meshes"]) - 1


def mesh_nach_name(j: dict) -> dict[str, int]:
    """Knotenname → Mesh-Index (für GLBs, die Blender mit Objekten an Identität exportiert)."""
    return {n.get("name"): n["mesh"] for n in j.get("nodes", []) if "mesh" in n and n.get("name")}


# ---------------------------------------------------------------------------------------------------------------------
# Entfernen und Aufräumen

def knoten_entfernen(j: dict, entfernen: set[int]) -> None:
    """Knoten (samt Unterbäumen) entfernen, Indizes in Szenen, Kindern, Skins und Animationen neu nummerieren."""
    alle = set()
    for i in entfernen:
        alle |= set(unterbaum(j, i))
    nodes = j.get("nodes", [])
    neu_index, k = {}, 0
    for i in range(len(nodes)):
        if i not in alle:
            neu_index[i] = k
            k += 1
    j["nodes"] = [n for i, n in enumerate(nodes) if i not in alle]
    for n in j["nodes"]:
        if "children" in n:
            n["children"] = [neu_index[c] for c in n["children"] if c in neu_index]
            if not n["children"]:
                n.pop("children")
    for s in j.get("scenes", []):
        s["nodes"] = [neu_index[c] for c in s.get("nodes", []) if c in neu_index]
    for s in j.get("skins", []):
        s["joints"] = [neu_index[c] for c in s.get("joints", []) if c in neu_index]
        if s.get("skeleton") is not None:
            s["skeleton"] = neu_index.get(s["skeleton"])
            if s["skeleton"] is None:
                s.pop("skeleton")
    for a in j.get("animations", []):
        kan = []
        for c in a.get("channels", []):
            n = c.get("target", {}).get("node")
            if n is None or n in neu_index:
                if n is not None:
                    c["target"]["node"] = neu_index[n]
                kan.append(c)
        a["channels"] = kan
    aufraeumen(j)


def aufraeumen(j: dict, bin_: bytearray | None = None) -> bytearray | None:
    """Ungenutzte Meshes entfernen (Indizes neu). Mit ``bin_``: zusätzlich ungenutzte Accessoren/Views weglassen und
    den Binärteil neu packen (Rückgabe: neuer Binärteil)."""
    benutzt = sorted({n["mesh"] for n in j.get("nodes", []) if "mesh" in n})
    if len(benutzt) != len(j.get("meshes", [])):
        neu = {m: k for k, m in enumerate(benutzt)}
        j["meshes"] = [j["meshes"][m] for m in benutzt]
        for n in j.get("nodes", []):
            if "mesh" in n:
                n["mesh"] = neu[n["mesh"]]
    if bin_ is None:
        return None
    acc = set()
    for m in j.get("meshes", []):
        for p in m.get("primitives", []):
            acc |= set(p.get("attributes", {}).values())
            if "indices" in p:
                acc.add(p["indices"])
            for t in p.get("targets", []) or []:
                acc |= set(t.values())
    for s in j.get("skins", []):
        if "inverseBindMatrices" in s:
            acc.add(s["inverseBindMatrices"])
    for a in j.get("animations", []):
        for s in a.get("samplers", []):
            acc |= {s["input"], s["output"]}
    acc_liste = sorted(acc)
    acc_neu = {a: k for k, a in enumerate(acc_liste)}
    views = set()
    for a in acc_liste:
        x = j["accessors"][a]
        if "bufferView" in x:
            views.add(x["bufferView"])
        if "sparse" in x:
            views |= {x["sparse"]["indices"]["bufferView"], x["sparse"]["values"]["bufferView"]}
    for img in j.get("images", []):
        if "bufferView" in img:
            views.add(img["bufferView"])
    view_liste = sorted(views)
    view_neu = {v: k for k, v in enumerate(view_liste)}
    neu_bin = bytearray()
    neue_views = []
    for v in view_liste:
        bv = dict(j["bufferViews"][v])
        start = bv.get("byteOffset", 0)
        while len(neu_bin) % 4:
            neu_bin += b"\0"
        daten = bytes(bin_[start: start + bv["byteLength"]])
        bv["byteOffset"] = len(neu_bin)
        bv["buffer"] = 0
        neu_bin += daten
        neue_views.append(bv)
    neue_acc = []
    for a in acc_liste:
        x = copy.deepcopy(j["accessors"][a])
        if "bufferView" in x:
            x["bufferView"] = view_neu[x["bufferView"]]
        if "sparse" in x:
            for t in ("indices", "values"):
                x["sparse"][t]["bufferView"] = view_neu[x["sparse"][t]["bufferView"]]
        neue_acc.append(x)
    j["accessors"], j["bufferViews"] = neue_acc, neue_views
    for img in j.get("images", []):
        if "bufferView" in img:
            img["bufferView"] = view_neu[img["bufferView"]]
    for m in j.get("meshes", []):
        for p in m.get("primitives", []):
            p["attributes"] = {k: acc_neu[v] for k, v in p.get("attributes", {}).items()}
            if "indices" in p:
                p["indices"] = acc_neu[p["indices"]]
            for t in p.get("targets", []) or []:
                for k in list(t):
                    t[k] = acc_neu[t[k]]
    for s in j.get("skins", []):
        if "inverseBindMatrices" in s:
            s["inverseBindMatrices"] = acc_neu[s["inverseBindMatrices"]]
    for a in j.get("animations", []):
        for s in a.get("samplers", []):
            s["input"], s["output"] = acc_neu[s["input"]], acc_neu[s["output"]]
    return neu_bin


def nur_unterbaum(j: dict, i: int) -> dict:
    """Kopie des JSON, in der nur der Unterbaum von Knoten ``i`` (mit seinen Vorfahren) übrig und sichtbar ist – z. B.
    für Vorschaubilder eines Zustands mit Programmen, die KHR_node_visibility nicht kennen. Clips fallen weg.
    Den Binärteil unverändert dazu schreiben (ungenutzte Daten stören nicht)."""
    j = copy.deepcopy(j)
    j.pop("animations", None)
    j.pop("skins", None) if not any("skin" in n for n in j.get("nodes", [])) else None
    e = eltern(j)
    kette = [i]
    while kette[-1] in e:
        kette.append(e[kette[-1]])
    behalten = set(kette) | set(unterbaum(j, i))
    for k in behalten:
        sichtbarkeit_setzen(j, k, True)
    weg = {k for k in range(len(j.get("nodes", []))) if k not in behalten}
    erreichbar = set()
    for w in wurzeln(j):
        erreichbar |= set(unterbaum(j, w))
    # Wurzeln entfernen, die nicht zur Kette gehören; in der Kette nur fremde Kinder
    knoten_entfernen(j, {k for k in weg if k not in e or e[k] in behalten or k not in erreichbar})
    return j


def ohne_ausgeblendete(j: dict) -> dict | None:
    """Kopie des JSON ohne die per KHR_node_visibility ausgeblendeten Knoten (samt Unterbäumen) – das Modell im
    Standardzustand, z. B. für Vorschaubilder mit Blender, dessen glTF-Import die Erweiterung nicht kennt (sonst lägen
    Wracks und Grundzustand übereinander). None, wenn nichts ausgeblendet ist oder danach kein Netz übrig bliebe.
    Den Binärteil unverändert dazu schreiben (ungenutzte Daten stören nicht)."""
    weg = {i for i, n in enumerate(j.get("nodes", [])) if ausgeblendet(n)}
    if not weg:
        return None
    j = copy.deepcopy(j)
    knoten_entfernen(j, weg)
    if not any("mesh" in n for n in j.get("nodes", [])):
        return None
    return j
