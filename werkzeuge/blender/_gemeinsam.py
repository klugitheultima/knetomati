"""Gemeinsame Helfer der Blender-Skripte (laufen mit `blender -b --python … -- args`).

Der reine Rechenteil (Maß-Logik) importiert bpy nicht, damit Tests ohne Blender laufen.
Innen wird immer in Blender-Koordinaten gerechnet (Z oben): breite = X, tiefe = Y, hoehe = Z.
Beim glTF-Import wird eine Y-oben-Datei so nach Z-oben gedreht, beim Export mit oben="+Y" zurück.
"""
from __future__ import annotations

import json
import sys

EINHEIT_M = {"m": 1.0, "cm": 0.01, "mm": 0.001}


# ----------------------------------------------------------------------------
# Reine Logik (ohne bpy)
# ----------------------------------------------------------------------------
def argumente() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def ergebnis(daten: dict) -> None:
    """Letzte Zeile der Ausgabe: ERGEBNIS {json}."""
    print("ERGEBNIS " + json.dumps(daten, ensure_ascii=False), flush=True)


def in_meter(wert: float, einheit: str) -> float:
    return float(wert) * EINHEIT_M.get(einheit or "m", 1.0)


def ist_wert(was: str, ausdehnung: tuple[float, float, float]) -> float | None:
    """Ist-Maß aus (X, Y, Z)-Ausdehnung in Blender-Koordinaten (Z oben).
    hoehe = Z, breite = X, tiefe = Y, laenge = max(X, Y) (Dateiachsen: max(X, Z)), grundriss = größere Bodenkante
    (bei Grundriss mit wert2 wird beides über `grundriss_faktor` geprüft)."""
    x, y, z = ausdehnung
    if was == "hoehe":
        return z
    if was == "breite":
        return x
    if was == "tiefe":
        return y
    if was == "laenge":
        return max(x, y)
    if was == "grundriss":
        return max(x, y)
    return None


def faktor_bereich(masse: list[dict], ausdehnung, standard_einheit: str = "m") -> dict:
    """Gleichmäßigen Skalierfaktor s bestimmen, der alle Maße möglichst erfüllt.

    Je Maß ein Intervall [lo, hi] für s; „genau“ legt lo = hi fest und gewinnt bei Konflikten.
    Ohne Zwang bleibt s = 1. Gibt {faktor, konflikt, details} zurück."""
    lo, hi = 0.0, float("inf")
    genau: list[float] = []
    details = []
    for m in masse or []:
        was = m.get("was")
        art = m.get("art", "genau")
        einheit = m.get("einheit") or standard_einheit
        if was == "grundriss":
            # Grundriss: wert × wert2 = Breite × Tiefe (X × Y); wert2 leer -> wert gilt für die größere Kante
            paare = [(max(ausdehnung[0], ausdehnung[1]), m.get("wert"))] if m.get("wert2") in (None, 0) else None
            if paare is None:
                a, b = sorted((ausdehnung[0], ausdehnung[1]), reverse=True)
                w1, w2 = sorted((m["wert"], m["wert2"]), reverse=True)
                paare = [(a, w1), (b, w2)]
        else:
            ist = ist_wert(was, ausdehnung)
            paare = [(ist, m.get("wert"))] if ist is not None else []
            if art == "bereich" and ist:
                w = in_meter(m["wert"], einheit)
                w2 = in_meter(m["wert2"], einheit) if m.get("wert2") else w
                lo = max(lo, min(w, w2) / ist)
                hi = min(hi, max(w, w2) / ist)
                details.append({"was": was, "ist_m": ist, "art": art})
                continue
        for ist, wert in paare:
            if not ist or wert is None:
                continue
            ziel = in_meter(wert, einheit)
            f = ziel / ist
            details.append({"was": was, "ist_m": ist, "ziel_m": ziel, "art": art})
            if art == "genau":
                genau.append(f)
                lo, hi = max(lo, f), min(hi, f)
            elif art == "hoechstens":
                hi = min(hi, f)
            elif art == "mindestens":
                lo = max(lo, f)
    konflikt = lo > hi * (1 + 1e-9)
    if genau:
        s = genau[0]
        konflikt = konflikt or any(abs(g - genau[0]) / genau[0] > 0.02 for g in genau)
    elif konflikt:
        s = 1.0
    else:
        s = min(max(1.0, lo), hi)
    return {"faktor": s, "konflikt": bool(konflikt), "details": details}


SPIELRAUM_ACHSE = 0.10   # eine Achse darf höchstens 10 % vom gleichmäßigen Faktor abweichen
ACHSEN_NAMEN = ("Breite (X)", "Tiefe (Y)", "Höhe (Z)")


def achsenziele(masse: list[dict], ausdehnung, standard_einheit: str = "m") -> dict[int, tuple[float, float]]:
    """Soll je Achse (0 = X, 1 = Y, 2 = Z in Blender-Koordinaten) als Intervall (lo, hi) in Metern.
    „genau“ gibt lo = hi; höchstens (0, w); mindestens (w, inf); Bereich (min, max). Mehrere Angaben zur selben Achse
    werden geschnitten (leerer Schnitt: die erste gilt). Länge und Grundriss gehen nach Größe auf die längere bzw. kürzere
    Bodenachse."""
    ziele: dict[int, tuple[float, float]] = {}

    def setze(achse, lo, hi):
        if achse in ziele:
            l2, h2 = max(ziele[achse][0], lo), min(ziele[achse][1], hi)
            if l2 <= h2:
                ziele[achse] = (l2, h2)
        else:
            ziele[achse] = (lo, hi)

    def intervall(m, wert):
        art = m.get("art", "genau")
        w = in_meter(wert, m.get("einheit") or standard_einheit)
        if art == "hoechstens":
            return 0.0, w
        if art == "mindestens":
            return w, float("inf")
        if art == "bereich":
            w2 = in_meter(m["wert2"], m.get("einheit") or standard_einheit) if m.get("wert2") else w
            return min(w, w2), max(w, w2)
        return w, w

    lang, kurz = (0, 1) if ausdehnung[0] >= ausdehnung[1] else (1, 0)
    arten = {m.get("was") for m in masse or [] if m.get("wert") is not None}
    if "laenge" in arten and "tiefe" in arten and "breite" not in arten:
        lang = 0          # Länge + Tiefe: Länge ist die Breitenachse (X), sonst kämen beide auf dieselbe Achse
    elif "laenge" in arten and "breite" in arten and "tiefe" not in arten:
        lang = 1
    for m in masse or []:
        was = m.get("was")
        if m.get("wert") is None:
            continue
        if was == "hoehe":
            setze(2, *intervall(m, m["wert"]))
        elif was == "breite":
            setze(0, *intervall(m, m["wert"]))
        elif was == "tiefe":
            setze(1, *intervall(m, m["wert"]))
        elif was == "laenge":
            setze(lang, *intervall(m, m["wert"]))
        elif was == "grundriss":
            if m.get("wert2"):
                a, b = sorted((m["wert"], m["wert2"]), reverse=True)
                setze(lang, *intervall(m, a))
                setze(kurz, *intervall(m, b))
            else:
                setze(lang, *intervall(m, m["wert"]))
    return ziele


def achsen_faktoren(masse: list[dict], ausdehnung, standard_einheit: str = "m", spielraum: float = SPIELRAUM_ACHSE) -> dict:
    """Skalierfaktoren je Achse (fx, fy, fz). Geht es gleichmäßig, sind alle gleich. Sonst wird jede Achse einzeln
    skaliert, aber höchstens um `spielraum` (10 %) vom gleichmäßigen Faktor weg. Der gleichmäßige Faktor liegt dabei in der
    geometrischen Mitte der nötigen Faktoren, damit sich die Abweichung gleichmäßig verteilt.
    Rückgabe: {faktoren, gleichmaessig (Faktor aus faktor_bereich), einzeln (bool), verzerrt (bool: Soll trotzdem verfehlt),
    hinweise [str]}."""
    f0 = faktor_bereich(masse, ausdehnung, standard_einheit)
    s0 = f0["faktor"]
    ziele = achsenziele(masse, ausdehnung, standard_einheit)
    ist = [max(float(v), 1e-9) for v in ausdehnung]
    # Passt gleichmäßig alles? Dann nichts Besonderes.
    if not f0["konflikt"] and all(lo / ist[a] - 1e-6 <= s0 <= hi / ist[a] + 1e-6 for a, (lo, hi) in ziele.items()):
        return {"faktoren": (s0, s0, s0), "gleichmaessig": s0, "einzeln": False, "verzerrt": False, "hinweise": []}
    # Wunschfaktor je Achse: der gleichmäßige Faktor, auf das erlaubte Intervall der Achse gedrückt
    wunsch = {a: min(max(s0, lo / ist[a]), hi / ist[a]) for a, (lo, hi) in ziele.items()}
    if not wunsch:
        return {"faktoren": (s0, s0, s0), "gleichmaessig": s0, "einzeln": False, "verzerrt": False, "hinweise": []}
    s = (min(wunsch.values()) * max(wunsch.values())) ** 0.5
    fak = []
    hinweise = []
    for a in range(3):
        if a in wunsch:
            f = min(max(wunsch[a], s / (1 + spielraum)), s * (1 + spielraum))
        else:
            f = s
        fak.append(f)
    ergebnis = [ist[a] * fak[a] for a in range(3)]
    verzerrt = False
    for a, (lo, hi) in ziele.items():
        if not (lo * 0.98 <= ergebnis[a] <= hi * 1.02):
            verzerrt = True
            soll = lo if lo == hi or ergebnis[a] < lo else hi
            hinweise.append(f"{ACHSEN_NAMEN[a]}: Soll {soll:.3g} m, erreicht {ergebnis[a]:.3g} m "
                            f"(Abweichung {abs(ergebnis[a] - soll) / soll * 100:.0f} %) – mehr als {spielraum * 100:.0f} % "
                            f"Verzerrung gegenüber dem gleichmäßigen Faktor wären nötig gewesen")
    return {"faktoren": tuple(fak), "gleichmaessig": s, "einzeln": True, "verzerrt": verzerrt, "hinweise": hinweise}


def braucht_drehung(masse: list[dict], ausdehnung, schwelle: float = 1.15) -> bool:
    """True, wenn der Auftrag Breite (X) und Tiefe (Y in Blender, Z in der Datei) hat und die längere
    Grundrissachse des Modells nicht zur längeren Soll-Achse passt (dann 90° um die Hochachse drehen)."""
    w = t = None
    for m in masse or []:
        if m.get("was") == "breite" and m.get("wert") and w is None:
            w = in_meter(m["wert"], m.get("einheit") or "m")
        elif m.get("was") == "tiefe" and m.get("wert") and t is None:
            t = in_meter(m["wert"], m.get("einheit") or "m")
        elif m.get("was") == "grundriss" and m.get("wert") and m.get("wert2") and w is None and t is None:
            # Grundriss „wert × wert2“ = Breite (X) × Tiefe, z. B. Mauer 8 x 2.1
            w = in_meter(m["wert"], m.get("einheit") or "m")
            t = in_meter(m["wert2"], m.get("einheit") or "m")
    # Länge zusammen mit Tiefe (oder Breite): Länge liegt auf der jeweils anderen Bodenachse
    lg = next((in_meter(m["wert"], m.get("einheit") or "m") for m in masse or [] if m.get("was") == "laenge" and m.get("wert")), None)
    if lg:
        if t and not w:
            w = lg
        elif w and not t:
            t = lg
    if not w or not t:
        return False
    x, y = ausdehnung[0], ausdehnung[1]
    if min(x, y) <= 0 or max(w, t) / min(w, t) < schwelle or max(x, y) / min(x, y) < schwelle:
        return False   # (fast) quadratisch: keine eindeutige Richtung
    return (x > y) != (w > t)


def bereich_geprueft(masse: list[dict], ausdehnung, standard_einheit="m", toleranz=0.02) -> list[dict]:
    """Prüft Maße gegen die tatsächliche Ausdehnung (für Berichte/Tests)."""
    res = []
    for m in masse or []:
        was, art = m.get("was"), m.get("art", "genau")
        einheit = m.get("einheit") or standard_einheit
        ist = ist_wert(was, ausdehnung)
        if ist is None:
            continue
        w = in_meter(m["wert"], einheit)
        w2 = in_meter(m["wert2"], einheit) if m.get("wert2") else None
        if art == "genau":
            ok = abs(ist - w) <= toleranz * w
        elif art == "hoechstens":
            ok = ist <= w * (1 + toleranz)
        elif art == "mindestens":
            ok = ist >= w * (1 - toleranz)
        else:
            lo, hi = (min(w, w2), max(w, w2)) if w2 else (w, w)
            ok = lo * (1 - toleranz) <= ist <= hi * (1 + toleranz)
        res.append({"was": was, "art": art, "soll_m": w, "ist_m": ist, "ok": ok})
    return res


# ----------------------------------------------------------------------------
# Blender-Teil (bpy erst hier)
# ----------------------------------------------------------------------------
def szene_leeren_und_laden(glb: str, oben: str = "+Y"):
    """GLB laden. Der glTF-Import nimmt Y-oben an; eine Datei mit oben="+Z" wird zurückgedreht,
    damit in Blender immer Z oben ist."""
    import math
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=glb)
    objs = netze()
    if not objs:
        raise RuntimeError("Die GLB enthält kein Netz.")
    if oben == "+Z":
        import mathutils
        rot = mathutils.Matrix.Rotation(-math.radians(90), 4, "X")
        for o in objs:
            if o.parent is None:
                o.matrix_world = rot @ o.matrix_world
        bpy.context.view_layer.update()
        transformationen_anwenden(objs)
    return objs


def netze():
    import bpy
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def dreiecke(objs=None) -> int:
    n = 0
    for o in objs or netze():
        me = o.data
        me.calc_loop_triangles()
        n += len(me.loop_triangles)
    return n


def eckpunkte(objs=None) -> int:
    return sum(len(o.data.vertices) for o in (objs or netze()))


def bbox(objs=None):
    """(min, max) als Tupel in Weltkoordinaten (Blender, Z oben)."""
    import mathutils
    mn = [1e18] * 3
    mx = [-1e18] * 3
    for o in objs or netze():
        for c in o.bound_box:
            w = o.matrix_world @ mathutils.Vector(c)
            for i in range(3):
                mn[i] = min(mn[i], w[i])
                mx[i] = max(mx[i], w[i])
    return tuple(mn), tuple(mx)


def ausdehnung(objs=None) -> tuple[float, float, float]:
    mn, mx = bbox(objs)
    return tuple(mx[i] - mn[i] for i in range(3))


def transformationen_anwenden(objs=None) -> None:
    """Transformationen in die Netzdaten backen (Objekt-Matrix -> Identität)."""
    import bpy
    objs = objs or netze()
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


def dateiachsen(vec_blender, oben: str = "+Y"):
    """Blender (X, Y, Z-oben) -> Dateiachsen. +Y: (x, z, -y) bzw. für Ausdehnungen (dx, dz, dy)."""
    x, y, z = vec_blender
    return (x, z, y) if oben == "+Y" else (x, y, z)


def materialien() -> list[str]:
    import bpy
    namen = []
    for o in netze():
        for m in o.data.materials:
            if m and m.name not in namen:
                namen.append(m.name)
    return namen


def normalen_nach_kantenwinkel(objs=None, grad: float = 35.0) -> str:
    """Flächen glatt schattieren, Kanten über `grad` hart (Blender 4.1+: Shade Smooth by Angle,
    setzt scharfe Kanten als Attribut, kein Modifier). Liefert den benutzten Weg als Text."""
    import math
    import bpy
    objs = objs if objs is not None else netze()
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
    if hasattr(bpy.ops.object, "shade_smooth_by_angle"):
        bpy.ops.object.shade_smooth_by_angle(angle=math.radians(grad), keep_sharp_edges=False)
        return "shade_smooth_by_angle" + gewichtete_normalen(objs)
    bpy.ops.object.shade_smooth()   # Notnagel für sehr alte Versionen
    for o in objs:
        if hasattr(o.data, "use_auto_smooth"):
            o.data.use_auto_smooth = True
            o.data.auto_smooth_angle = math.radians(grad)
    return "auto_smooth"


def gewichtete_normalen(objs) -> str:
    """Normalen nach Flächengröße gewichten: große, fast ebene Flächen werden gleichmäßig hell statt
    fleckiger Farbverläufe über schiefe Dreiecke (wichtig nach starkem Reduzieren). Scharfe Kanten bleiben."""
    import bpy
    ok = 0
    for o in objs:
        try:
            bpy.context.view_layer.objects.active = o
            m = o.modifiers.new("knet_gewichtet", "WEIGHTED_NORMAL")
            m.keep_sharp = True
            m.mode = "FACE_AREA"
            bpy.ops.object.modifier_apply(modifier=m.name)
            ok += 1
        except Exception:   # noqa: BLE001 – ohne Gewichtung bleibt die normale Glättung
            pass
    return " + gewichtete Normalen" if ok else ""


def exportieren(pfad: str, oben: str = "+Y", extras: bool = False) -> None:
    """Nur Netze exportieren. extras=True nimmt Custom Properties mit (z. B. Material-extras „knetomati“ einer
    Version mit Materialplätzen, die sonst beim Reduzieren verloren gingen)."""
    import bpy
    bpy.ops.object.select_all(action="DESELECT")
    for o in netze():
        o.select_set(True)
    kw = dict(filepath=pfad, export_format="GLB", use_selection=True, export_yup=(oben == "+Y"),
              export_apply=False)
    eigenschaften = bpy.ops.export_scene.gltf.get_rna_type().properties
    if "export_normals" in eigenschaften:
        kw["export_normals"] = True   # harte Kanten (aufgetrennte Normalen) mitnehmen
    if "export_vertex_color" in eigenschaften:
        kw["export_vertex_color"] = "ACTIVE"   # Vertexfarben (TRELLIS) immer mitnehmen
    if extras and "export_extras" in eigenschaften:
        kw["export_extras"] = True
    bpy.ops.export_scene.gltf(**kw)


def fehler_beenden(e: Exception) -> None:
    import traceback
    traceback.print_exc()
    ergebnis({"fehler": f"{type(e).__name__}: {e}"})
    sys.exit(1)
