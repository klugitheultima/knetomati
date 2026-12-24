"""Freilaufprüfung für Gelenkteile (core/dienste/freilauf.py)."""
import json
import math
import struct

import numpy as np
import pytest

from core.dienste import freilauf as fl


def quader(mn, mx) -> np.ndarray:
    (x0, y0, z0), (x1, y1, z1) = mn, mx
    p = np.array([[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
                  [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], float)
    f = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
         (3, 6, 2), (3, 7, 6), (0, 4, 7), (0, 7, 3), (1, 2, 6), (1, 6, 5)]
    return p[np.array(f)]


def test_abstand_quader():
    a = quader((0, 0, 0), (1, 1, 1))
    b = quader((1.3, 0, 0), (2, 1, 1))
    r = fl.abstand(a, b, grenze=1.0)
    assert r["abstand_m"] == pytest.approx(0.3, abs=1e-6) and not r["schnitt"]
    r = fl.abstand(a, quader((0.5, 0.5, 0.5), (2, 2, 2)), grenze=1.0)
    assert r["schnitt"] and r["abstand_m"] == 0.0
    assert fl.abstand(a, b, grenze=0.1)["abstand_m"] is None          # weiter als die Grenze
    # Kante gegen Kante (schräg): Abstand nur über Strecke–Strecke richtig
    c = fl.anwenden(quader((-0.5, -0.5, -0.5), (0.5, 0.5, 0.5)), fl.drehmatrix([0, 0, 1], [0, 0, 0], math.pi / 4))
    c = fl.anwenden(c, fl.drehmatrix([1, 0, 0], [0, 0, 0], math.pi / 4))
    c = c + np.array([0.5 + math.sqrt(0.5) + 0.2, 0.5, 2.0])
    e = fl.abstand(a, c, grenze=5)
    assert e["abstand_m"] is not None and e["abstand_m"] > 0
    # gekreuzte Dreiecke ohne Punkt im anderen Dreieck: nächste Stelle Kante–Kante, Abstand genau 1
    t1 = np.array([[[0, 0, 0], [1, 0, 0], [0.5, -1, 0]]], float)
    t2 = np.array([[[0.5, 1, -1], [0.5, 1, 1], [0.5, 2, 0]]], float)
    d, s, pa, pb = fl.dreieck_abstaende(t1, t2)
    assert d[0] == pytest.approx(1.0) and not s[0] and pa[0] == pytest.approx([0.5, 0, 0])


def test_drehbereich_ausleger_ueber_klotz():
    """Ausleger dreht um Y über einem Klotz: in zwei Sektoren Schnitt, sonst frei; Luft wird gemeldet."""
    arm = quader((0.0, 1.0, -0.1), (2.0, 1.2, 0.1))         # Arm von der Drehachse nach +X, Unterkante y 1,0
    klotz = quader((1.2, 0.0, -0.3), (1.8, 1.1, 0.3))       # Klotz bei +X, ragt bis y 1,1 hoch
    erg = fl.drehbereich(arm, klotz, [0, 1, 0], [0, 0, 0], 0, 360, 10, grenze=0.5, luft=0.05)
    assert len(erg["posen"]) == 36 and not erg["frei"]
    schnitt = {z["pose"] for z in erg["posen"] if z["schnitt"]}
    assert 0 in schnitt and 180 not in schnitt
    assert erg["posen"][18]["abstand_m"] is None                # gegenüber: weit weg
    # Klotz auf 0,9 m gekürzt: überall frei, kleinster Abstand 0,1 m (Unterkante 1,0)
    erg = fl.drehbereich(arm, quader((1.2, 0.0, -0.3), (1.8, 0.9, 0.3)), [0, 1, 0], [0, 0, 0], 0, 360, 10,
                         luft=0.05)
    assert erg["frei"] and erg["kleinster_abstand_m"] == pytest.approx(0.1, abs=1e-6)


def test_winkel_liste():
    assert fl.winkel_liste(0, 360, 10)[-1] == 350
    assert fl.winkel_liste(-8.6, 20, 5) == pytest.approx([-8.6, -3.6, 1.4, 6.4, 11.4, 16.4, 20])


def _glb_schreiben(pfad, teile):
    """Minimale GLB: teile = [(name, eltern|None, translation, dreiecke (n,3,3) lokal)]."""
    nodes, meshes, acc, views, blob = [], [], [], [], b""
    for name, _, t, tris in teile:
        n = {"name": name, "translation": list(t)}
        if tris is not None:
            v = np.asarray(tris, np.float32).reshape(-1, 3)
            i = np.arange(len(v), dtype=np.uint32)
            for daten, typ, art in ((v, 5126, "VEC3"), (i, 5125, "SCALAR")):
                views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": daten.nbytes})
                a = {"bufferView": len(views) - 1, "componentType": typ, "count": len(daten), "type": art}
                if art == "VEC3":
                    a.update({"min": v.min(0).tolist(), "max": v.max(0).tolist()})
                acc.append(a)
                blob += daten.tobytes()
            meshes.append({"primitives": [{"attributes": {"POSITION": len(acc) - 2}, "indices": len(acc) - 1}]})
            n["mesh"] = len(meshes) - 1
        nodes.append(n)
    namen = [t[0] for t in teile]
    for k, (_, eltern, _, _) in enumerate(teile):
        if eltern:
            nodes[namen.index(eltern)].setdefault("children", []).append(k)
    wurzeln = [k for k, t in enumerate(teile) if not t[1]]
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": wurzeln}], "nodes": nodes, "meshes": meshes,
         "accessors": acc, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    js = json.dumps(j).encode()
    js += b" " * (-len(js) % 4)
    blob += b"\0" * (-len(blob) % 4)
    with open(pfad, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(blob), 0x004E4942) + blob)
    return pfad


def test_glb_freilauf_turm_mit_korb(tmp_path):
    """Turm (Knoten im Drehpunkt) mit Korb als Kind; der Korb streift einen Kasten auf der Wanne."""
    p = _glb_schreiben(tmp_path / "t.glb", [
        ("Wanne", None, (0, 0, 0), quader((-1, 0, -2), (1, 1, 2))),
        ("Kasten", "Wanne", (0, 0, 0), quader((-0.5, 1.0, 1.4), (0.5, 1.5, 1.9))),
        ("Turm", None, (0, 1.0, 0), quader((-0.8, 0.05, -0.8), (0.8, 1.0, 0.8))),
        ("Korb", "Turm", (0, 0, 0), quader((-0.4, 0.4, 0.8), (0.4, 0.8, 1.6))),   # Unterkante Welt-y 1,4
    ])
    assert fl.knoten_lage(p, "Turm") == pytest.approx([0, 1, 0])
    assert len(fl.dreiecke(p, ["Turm"])) == 24 and len(fl.dreiecke(p, ["Turm"], unterbaum=False)) == 12
    erg = fl.glb_freilauf(p, "Turm", [0, 1, 0], von_grad=0, bis_grad=360, schritt_grad=30, luft=0.05)
    assert erg["posen_mit_schnitt"] > 0 and not erg["frei"]
    assert erg["dreiecke_fest"] == 24
    # nur gegen den Kasten messen, Korb bei 180° liegt vorn über der Wanne und ist frei
    erg = fl.glb_freilauf(p, "Turm", [0, 1, 0], fest=["Kasten"], von_grad=150, bis_grad=210, schritt_grad=30)
    assert erg["posen_mit_schnitt"] == 0
    with pytest.raises(ValueError):
        fl.glb_freilauf(p, "Gibtsnicht", [0, 1, 0])


def test_mcp_freilauf_pruefen(tmp_path):
    import mcp_server
    from core.dienste import projekte
    p = projekte.anlegen("Freilauf", "godot")
    b = projekte.bereich_anlegen(p["id"], "Fahrzeuge")
    m = projekte.modell_anlegen(p["id"], b, "Probe")
    _, vdir = projekte.neue_version(p["id"], b, m)
    _glb_schreiben(vdir / "modell.glb", [
        ("Wanne", None, (0, 0, 0), quader((-1, 0, -2), (1, 1, 2))),
        ("Kasten", "Wanne", (0, 0, 0), quader((-0.5, 1.0, 1.4), (0.5, 1.5, 1.9))),
        ("Turm", None, (0, 1.0, 0), quader((-0.8, 0.05, -0.8), (0.8, 1.0, 0.8))),
        ("Korb", "Turm", (0, 0, 0), quader((-0.4, 0.6, 0.8), (0.4, 0.8, 1.6))),   # Unterkante 1,6: 0,1 m Luft
    ])
    r = mcp_server.call_tool("freilauf_pruefen", {"projekt": p["id"], "bereich": b, "modell": m, "beweglich": "Turm",
                                                  "achse": [0, 1, 0], "schritt": 45, "luft": 0.04})
    assert not r.get("isError"), r
    d = json.loads(r["content"][0]["text"])
    assert d["version"] == 1 and d["frei"] and d["kleinster_abstand_m"] == pytest.approx(0.05, abs=1e-6)
    assert len(d["posen"]) == 8
    r = mcp_server.call_tool("freilauf_pruefen", {"projekt": p["id"], "bereich": b, "modell": m, "beweglich": "Fehlt",
                                                  "achse": [0, 1, 0]})
    assert r.get("isError")


def test_zwei_gelenke_drehteil_mit_ausleger():
    """Drehteil (um Y) mit Ausleger (um X am Drehteil): gesenkt trifft der Ausleger einen Klotz nur in einem Sektor."""
    drehteil = quader((-0.5, 1.0, -0.5), (0.5, 1.5, 0.5))
    ausleger = quader((-0.1, 1.2, -3.0), (0.1, 1.4, -0.5))     # zeigt nach −Z, Gelenk bei (0, 1,3, −0,5)
    klotz = quader((-0.4, 0.0, -2.8), (0.4, 0.9, -2.0))        # vorn unter dem Ausleger
    w1 = fl.winkel_liste(0, 360, 30)
    w2 = [-10.0, 0.0, 10.0]                                     # um +X: positiv hebt die Spitze (−Z)
    erg = fl.zwei_gelenke(drehteil, ausleger, klotz, [0, 1, 0], [0, 0, 0], w1, [1, 0, 0], [0, 1.3, -0.5], w2,
                          grenze=1.0, luft=0.05)
    assert len(erg["posen"]) == 36 and len(erg["je_winkel1"]) == 12
    vorn = erg["je_winkel1"][0]
    assert vorn["beruehrt_winkel2"] == [-10.0] and vorn["frei_winkel2"] == [0.0, 10.0]
    hinten = erg["je_winkel1"][6]                               # 180°: Ausleger zeigt weg vom Klotz
    assert hinten["beruehrt_winkel2"] == []
    assert not erg["frei"] and erg["schlechteste_pose"][1] == -10.0
    # waagerecht vorn: Unterkante Ausleger 1,2 über Klotz 0,9 → 0,3 m
    p = next(z for z in erg["posen"] if z["winkel1"] == 0 and z["winkel2"] == 0)
    assert p["abstand_m"] == pytest.approx(0.3, abs=1e-6) and p["teil"] == 2
    # Drehung 1 wirkt auch auf Gelenk 2: bei 90° liegt der Ausleger über −X, der Klotz dort trifft gesenkt
    klotz_x = quader((-2.8, 0.0, -0.4), (-2.0, 0.9, 0.4))
    e2 = fl.zwei_gelenke(drehteil, ausleger, klotz_x, [0, 1, 0], [0, 0, 0], [0, 90], [1, 0, 0], [0, 1.3, -0.5], w2,
                         grenze=1.0)
    assert e2["je_winkel1"][0]["beruehrt_winkel2"] == [] and e2["je_winkel1"][1]["beruehrt_winkel2"] == [-10.0]
    with pytest.raises(ValueError):
        fl.zwei_gelenke(drehteil, ausleger, klotz, [0, 1, 0], [0, 0, 0], [], [1, 0, 0], [0, 1.3, -0.5], w2)


def test_glb_zwei_gelenke(tmp_path):
    p = _glb_schreiben(tmp_path / "z.glb", [
        ("Wanne", None, (0, 0, 0), quader((-1, 0, -3), (1, 0.9, 3))),
        ("Turm", None, (0, 1.0, 0), quader((-0.5, 0.0, -0.5), (0.5, 0.5, 0.5))),
        ("Arm", "Turm", (0, 0.3, -0.5), quader((-0.1, -0.1, -2.5), (0.1, 0.1, 0.0))),   # Unterkante Welt-y 1,2
    ])
    erg = fl.glb_zwei_gelenke(p, "Turm", "Arm", [0, 1, 0], [1, 0, 0], [0, 180], [-10, 0, 10], grenze=1.0)
    assert erg["punkt2"] == pytest.approx([0, 1.3, -0.5]) and erg["dreiecke_fest"] == 12
    assert erg["dreiecke_teil1"] == 12 and erg["dreiecke_teil2"] == 12
    # gesenkt um 10° reicht die Spitze 2,5 m vor dem Gelenk um ~0,43 m tiefer: Schnitt mit der Wanne (0,9)
    assert all(e["beruehrt_winkel2"] == [-10.0] for e in erg["je_winkel1"])
    p0 = erg["posen"][1]                                   # 0° | 0°: Turm-Unterkante 1,0 über der Wanne (0,9)
    assert p0["abstand_m"] == pytest.approx(0.1, abs=1e-6) and p0["teil"] == 1
    with pytest.raises(ValueError):
        fl.glb_zwei_gelenke(p, "Arm", "Turm", [0, 1, 0], [1, 0, 0], [0], [0])
