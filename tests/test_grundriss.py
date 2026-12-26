"""Grundriss-Beilage (core/dienste/grundriss.py): Schema, Prüfung gegen synthetische GLBs, Draufsicht, Overlay, MCP."""
from __future__ import annotations

import base64
import io
import json
import struct
from pathlib import Path

import numpy as np
import pytest

from core.dienste import grundriss as gr
from tests.demo_glb import _Bau, _quat

DICKE, HOEHE = 0.3, 2.6
ACHSE = [(-3.0, -2.5), (3.0, -2.5), (3.0, 2.5), (-3.0, 2.5)]       # gegen den Uhrzeigersinn in x/z
TUER = {"art": "tuer", "wand": 0, "mitte": [-1.0, -2.5], "breite": 1.4, "hoehe": 2.2, "bruestung": 0.0,
        "knoten": "Tuer"}
FENSTER = {"art": "fenster", "wand": 2, "mitte": [0.5, 2.5], "breite": 1.2, "hoehe": 1.0, "bruestung": 0.9}


class _Haus(_Bau):
    """Wie _Bau, aber mit zweitem Material „Glass“."""

    def kasten(self, lo, hi, material=0):
        m = super().kasten(lo, hi)
        m["primitives"][0]["material"] = material
        return m

    def schreiben(self, pfad: Path, j: dict):
        j.update({"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(self.bin)}], "bufferViews": self.views,
                  "accessors": self.acc, "materials": [{"name": "Plaster"}, {"name": "Glass"}]})
        jb = json.dumps(j).encode()
        jb += b" " * (-len(jb) % 4)
        gesamt = 12 + 8 + len(jb) + 8 + len(self.bin)
        Path(pfad).write_bytes(struct.pack("<4sII", b"glTF", 2, gesamt) + struct.pack("<I4s", len(jb), b"JSON") + jb
                               + struct.pack("<I4s", len(self.bin), b"BIN\0") + bytes(self.bin))


def _wand_kaesten(von, nach, dicke, y0, y1, loecher):
    """Achsparallele Wand als Kästen; loecher = [(s0, s1, ya, yb)] entlang der Wand ab ``von``. Die Wand reicht an
    beiden Enden um die halbe Dicke weiter (geschlossene Ecken)."""
    a, b = np.asarray(von, float), np.asarray(nach, float)
    L = float(np.linalg.norm(b - a))
    u = (b - a) / L
    n = np.array([-u[1], u[0]])
    stuecke, s = [], -dicke / 2
    for s0, s1, ya, yb in sorted(loecher):
        stuecke.append((s, s0, y0, y1))
        stuecke.append((s0, s1, y0, ya))
        stuecke.append((s0, s1, yb, y1))
        s = s1
    stuecke.append((s, L + dicke / 2, y0, y1))
    out = []
    for sa, sb, ya, yb in stuecke:
        if sb - sa < 1e-6 or yb - ya < 1e-6:
            continue
        ecken = np.array([a + u * sa + n * dicke / 2, a + u * sb - n * dicke / 2])
        lo, hi = ecken.min(0), ecken.max(0)
        out.append(((lo[0], ya, lo[1]), (hi[0], yb, hi[1])))
    return out


def haus(pfad: Path, kiste_in_tuer=False, fenster_zu=False, dach_aus=False, ohne_clip=False,
         obergeschoss=False, laden_zu=False, laden_extras=None) -> Path:
    """Ein Raum 6 × 5 m (Achsen), Wände 0,3 m, lichte Höhe 2,6 m, Tür (Knoten „Tuer“ mit Clip) in Wand 0, Fenster mit
    Glas und Sprosse in Wand 2, Bodenplatte, Dach „Roof“ als Platte 2,6 … 2,8 m."""
    b = _Haus()
    meshes, nodes, wurzel = [], [], []

    def knoten(name, kaesten, material=0, **extra):
        for k, (lo, hi) in enumerate(kaesten):
            meshes.append(b.kasten(lo, hi, material))
            nodes.append({"name": name if len(kaesten) == 1 else f"{name}_{k}", "mesh": len(meshes) - 1})
            wurzel.append(len(nodes) - 1)
        if extra and len(kaesten) == 1:
            nodes[-1].update(extra)

    knoten("Boden", [((-3.15, -0.2, -2.65), (3.15, 0.0, 2.65))])
    for wi in range(4):
        von, nach = ACHSE[wi], ACHSE[(wi + 1) % 4]
        loecher = []
        L = float(np.hypot(nach[0] - von[0], nach[1] - von[1]))
        for o in (TUER, FENSTER):
            if o["wand"] != wi or (o is FENSTER and fenster_zu):
                continue
            s = float(np.dot(np.subtract(o["mitte"], von), np.subtract(nach, von)) / L)
            loecher.append((s - o["breite"] / 2, s + o["breite"] / 2, o["bruestung"], o["bruestung"] + o["hoehe"]))
        knoten(f"Wand{wi}", _wand_kaesten(von, nach, DICKE, 0.0, HOEHE, loecher))
    # Fenster: Glas (zählt nicht) und eine senkrechte Sprosse in der Mitte
    knoten("Scheibe", [((-0.1, 0.9, 2.49), (1.1, 1.9, 2.51))], material=1)
    knoten("Sprosse", [((0.48, 0.9, 2.47), (0.52, 1.9, 2.53))])
    if laden_zu:                                      # geschlossener Klappladen vor dem Fenster (blickdicht)
        knoten("Laden", [((-0.15, 0.85, 2.66), (1.15, 1.95, 2.70))],
               **({"extras": laden_extras} if laden_extras else {}))
    # Türblatt (geschlossen im Lichtmaß, beweglich)
    knoten("Tuer", [((-1.68, 0.01, -2.52), (-0.32, 2.18, -2.48))])
    dach = {"extensions": {"KHR_node_visibility": {"visible": False}}} if dach_aus else {}
    knoten("Roof", [((-3.15, 2.6, -2.65), (3.15, 2.8, 2.65))], **dach)
    if kiste_in_tuer:
        knoten("Kiste", [((-1.3, 0.0, -2.75), (-0.7, 1.0, -2.25))])
    j = {"scene": 0, "scenes": [{"nodes": wurzel}], "nodes": nodes, "meshes": meshes}
    if not ohne_clip:
        tuer = next(i for i, n in enumerate(nodes) if n["name"] == "Tuer")
        t = b.daten("f", [0.0, 1.0], "SCALAR", 5126, True)
        r = b.daten("4f", [_quat((0, 1, 0), 0), _quat((0, 1, 0), 90)], "VEC4", 5126)
        j["animations"] = [{"name": "Tuer_Oeffnen", "samplers": [{"input": t, "output": r}],
                            "channels": [{"sampler": 0, "target": {"node": tuer, "path": "rotation"}}]}]
    b.schreiben(pfad, j)
    return Path(pfad)


def plan(**aend) -> dict:
    waende = [{"von": list(ACHSE[i]), "nach": list(ACHSE[(i + 1) % 4]), "dicke": DICKE} for i in range(4)]
    g = {"name": "EG", "boden_y": 0.0, "hoehe": HOEHE, "waende": waende, "oeffnungen": [dict(TUER), dict(FENSTER)],
         "raeume": [{"name": "Stube", "polygon": [[-2.85, -2.35], [2.85, -2.35], [2.85, 2.35], [-2.85, 2.35]],
                     "begehbar": True}]}
    g.update(aend)
    return {"format": 1, "geschosse": [g], "dach": {"knoten": "Roof", "ausblendbar": False}}


def _punkte(erg) -> dict:
    return {p["punkt"]: p for p in erg["punkte"]}


# ---------------------------------------------------------------------------------------------------------------------

def test_raum_mit_tuer_und_fenster_ist_in_ordnung(tmp_path):
    glb = haus(tmp_path / "haus.glb")
    erg = gr.pruefen(glb, plan())
    p = _punkte(erg)
    assert erg["ok"] is True, erg["punkte"]
    assert p["Grundriss: Format"]["ok"] is True
    assert p["Grundriss: Öffnungen frei"]["ok"] is True
    assert p["Grundriss: bewegliche Öffnungen"]["ok"] is True
    assert p["Grundriss: Wände auf Geometrie"]["ok"] is True
    assert p["Grundriss: Räume begehbar"]["ok"] is True
    assert p["Grundriss: Dach"]["ok"] is True
    eg = erg["geschosse"][0]
    tuer, fenster = eg["oeffnungen"]
    assert tuer["knoten"]["clips"] == ["Tuer_Oeffnen"]
    assert tuer["gemessen"]["breite"] == pytest.approx(1.4, abs=0.03)       # Lichtmaß gemessen
    assert tuer["gemessen"]["hoehe"] == pytest.approx(2.2, abs=0.03)
    assert fenster["frei_anteil"] == 1.0                                   # Glas zählt nicht, Sprosse fällt dazwischen
    assert all(w["dicke_gemessen"] == pytest.approx(DICKE, abs=0.01) for w in eg["waende"])
    raum = eg["raeume"][0]
    assert raum["boden_anteil"] == 1.0 and raum["lichte_hoehe_mitte"] == pytest.approx(HOEHE, abs=0.01)


def test_verstellte_oeffnungen(tmp_path):
    glb = haus(tmp_path / "haus.glb", kiste_in_tuer=True, fenster_zu=True)
    erg = gr.pruefen(glb, plan())
    p = _punkte(erg)
    assert erg["ok"] is False
    assert p["Grundriss: Öffnungen frei"]["ok"] is False
    tuer, fenster = erg["geschosse"][0]["oeffnungen"]
    assert tuer["ok"] is False and tuer["im_weg"] == ["Kiste"]             # das Türblatt (Knoten) zählt nicht
    assert fenster["ok"] is False and fenster["frei_anteil"] == 0.0        # Wand ohne Fensterloch
    assert "Kiste" in p["Grundriss: Öffnungen frei"]["text"]
    # Draufsicht markiert die verstellten Öffnungen rot, Overlay ebenso
    linien = gr.overlay_linien(plan(), erg)
    oe = [l for l in linien if l["art"] == "oeffnung"]
    assert [l["ok"] for l in oe] == [False, False] and {l["farbe"] for l in oe} == {gr.FARBEN["fehler"]}


def test_fehlerfaelle(tmp_path):
    # Schema
    falsch = plan()
    g = falsch["geschosse"][0]
    g["raeume"][0]["polygon"].append([-2.85, -2.35])                       # doppelter Schlusspunkt
    g["oeffnungen"].append({"art": "luke", "wand": 9, "mitte": [0, 0], "breite": 1, "hoehe": 1})
    g["oeffnungen"].append({"art": "tuer", "wand": 1, "mitte": [3.4, 0.0], "breite": 1.0, "hoehe": 2.0})
    falsch["dach"]["ausblendbar"] = True
    s = gr.schema_pruefen(falsch)
    text = " | ".join(s["fehler"])
    assert s["ok"] is False
    assert "doppeltem Schlusspunkt" in text and "art muss" in text and "kein Wandindex" in text
    assert "neben der Achse" in text and "ausblendbar" in text
    erg = gr.pruefen(haus(tmp_path / "a.glb"), falsch)
    assert erg["ok"] is False and len(erg["punkte"]) == 1                  # bei Schemafehlern keine GLB-Prüfung
    with pytest.raises(ValueError):
        gr.schreiben(tmp_path, falsch)

    # Modell: Dach ausgeblendet, Tür ohne Clip, Raum ohne Boden, Treppe ohne Geschosswechsel im Schema
    glb = haus(tmp_path / "b.glb", dach_aus=True, ohne_clip=True)
    pl = plan()
    pl["geschosse"][0]["raeume"].append({"name": "Draussen", "polygon": [[10, 10], [12, 10], [12, 12], [10, 12]],
                                         "begehbar": True})
    erg = gr.pruefen(glb, pl)
    p = _punkte(erg)
    assert p["Grundriss: Dach"]["ok"] is False and "ausgeblendet" in p["Grundriss: Dach"]["text"]
    assert p["Grundriss: bewegliche Öffnungen"]["ok"] is False
    assert p["Grundriss: Räume begehbar"]["ok"] is False and "Draussen" in p["Grundriss: Räume begehbar"]["text"]
    # Ohne Dach fehlt die Decke → lichte Höhe ist unbegrenzt, die Stube bleibt begehbar
    assert erg["geschosse"][0]["raeume"][0]["ok"] is True

    # Tür-Knoten fehlt ganz, Wand ohne Geometrie
    pl = plan()
    pl["geschosse"][0]["oeffnungen"][0]["knoten"] = "Gibts/Nicht"
    pl["geschosse"][0]["waende"].append({"von": [-3, 6], "nach": [3, 6], "dicke": 0.3})
    erg = gr.pruefen(haus(tmp_path / "c.glb"), pl)
    p = _punkte(erg)
    assert "fehlt" in p["Grundriss: bewegliche Öffnungen"]["text"]
    assert p["Grundriss: Wände auf Geometrie"]["ok"] is False and "Wand 4" in p["Grundriss: Wände auf Geometrie"]["text"]


def test_treppen_zwischen_geschossen(tmp_path):
    glb = haus(tmp_path / "haus.glb")
    pl = plan()
    pl["geschosse"].append({"name": "OG", "boden_y": 2.8, "hoehe": 2.0, "waende": [], "oeffnungen": [], "raeume": []})
    pl["geschosse"][0]["treppen"] = [{"von": [2.0, 0.0, 0.0], "nach": [2.0, 2.8, 1.5], "breite": 0.9}]
    erg = gr.pruefen(glb, pl)
    assert _punkte(erg)["Grundriss: Treppen"]["ok"] is True
    pl["geschosse"][0]["treppen"] = [{"von": [2.0, 0.0, 0.0], "nach": [9.0, 2.8, 9.0], "breite": 0.9}]
    erg = gr.pruefen(glb, pl)
    assert _punkte(erg)["Grundriss: Treppen"]["ok"] is False
    pl["geschosse"][0]["treppen"] = [{"von": [2.0, 0.0, 0.0], "nach": [2.0, 0.0, 1.5], "breite": 0.9}]
    assert "kein Geschosswechsel" in " ".join(gr.schema_pruefen(pl)["fehler"])


def test_aus_waenden_draufsicht_overlay(tmp_path):
    waende = [{"von": list(ACHSE[i]), "nach": list(ACHSE[(i + 1) % 4]), "dicke": DICKE, "name": n}
              for i, n in enumerate(["sued", "ost", "nord", "west"])]
    g = gr.grundriss_aus_waenden(waende, [{"art": "tuer", "wand": "sued", "abstand": 2.0, "breite": 1.4, "hoehe": 2.2,
                                           "knoten": "Tuer"},
                                          {"art": "fenster", "wand": 2, "mitte": [0.5, 2.5], "breite": 1.2,
                                           "hoehe": 1.0, "bruestung": 0.9}], hoehe=HOEHE)
    assert gr.schema_pruefen(g)["ok"] is True
    eg = g["geschosse"][0]
    assert eg["oeffnungen"][0]["mitte"] == [-1.0, -2.5]
    assert sorted(map(tuple, eg["raeume"][0]["polygon"])) == sorted(
        [(-2.85, -2.35), (2.85, -2.35), (2.85, 2.35), (-2.85, 2.35)])
    assert g["dach"] == {"knoten": "Roof", "ausblendbar": False}
    erg = gr.pruefen(haus(tmp_path / "haus.glb"), g)
    assert erg["ok"] is True, erg["punkte"]

    from PIL import Image
    png = gr.draufsicht(g, erg, tmp_path / "grundriss.png")
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and (tmp_path / "grundriss.png").is_file()
    bild = Image.open(io.BytesIO(png))
    assert bild.width > 300 and bild.height > 250
    linien = gr.overlay_linien(g, erg)
    arten = [l["art"] for l in linien]
    assert arten.count("wand") == 4 and arten.count("oeffnung") == 2 and arten.count("raum") == 1
    tuer = next(l for l in linien if l["name"] == "tuer")
    assert tuer["farbe"] == gr.FARBEN["tuer"] and len(tuer["punkte"]) == 4
    assert max(p[1] for p in tuer["punkte"]) == pytest.approx(2.2)


def test_pruefliste_und_mcp(tmp_path):
    import mcp_server
    from core.dienste import projekte, versionen
    pid = projekte.anlegen("Spiel", "godot")["id"]
    b = projekte.bereich_anlegen(pid, "Gebaeude")
    m = projekte.modell_anlegen(pid, b, "Haus")
    n, vd = projekte.neue_version(pid, b, m)
    haus(vd / "modell.glb", kiste_in_tuer=True)
    assert not [p for p in versionen.pruefliste(pid, None, vd) if p["punkt"].startswith("Grundriss")]  # ohne Beilage
    gr.schreiben(vd, plan())
    pl = {p["punkt"]: p for p in versionen.pruefliste(pid, None, vd)}
    assert pl["Grundriss: Öffnungen frei"]["ok"] is False and pl["Grundriss: Dach"]["ok"] is True

    r = mcp_server.call_tool("grundriss_pruefen", {"projekt": pid, "bereich": b, "modell": m})
    assert not r.get("isError"), r
    d = json.loads(r["content"][0]["text"])
    assert d["version"] == n and d["ok"] is False
    bild = [c for c in r["content"] if c["type"] == "image"]
    assert bild and base64.b64decode(bild[0]["data"])[:4] == b"\x89PNG"
    # Kiste weg, eigener Entwurf übergeben und gespeichert
    haus(vd / "modell.glb")
    pl2 = plan()
    pl2["geschosse"][0]["raeume"][0]["name"] = "Werkstatt"
    r = mcp_server.call_tool("grundriss_pruefen", {"projekt": pid, "bereich": b, "modell": m, "grundriss": pl2,
                                                   "speichern": True})
    d = json.loads(r["content"][0]["text"])
    assert d["ok"] is True, d["punkte"]
    assert json.loads((vd / "beilagen" / "grundriss.json").read_text())["geschosse"][0]["raeume"][0]["name"] == "Werkstatt"
    assert (vd / "vorschau" / "grundriss.png").is_file()
