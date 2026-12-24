"""Baugruppen: Spec prüfen, Trennergebnis lesen, Zusammenbau in Blender (echte kleine GLBs), Ablauf mit Ersatz-Bausteinen."""
import json
import math
import shutil
import struct
import sys
import time
from pathlib import Path

import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))

from core.dienste import auftraege, baugruppen, glb, projekte, versionen  # noqa: E402
from core.motoren import blender, warteschlange  # noqa: E402

HAT_BLENDER = bool(blender.blender_bin())
braucht_blender = pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")


def quader_glb(pfad: Path, groesse=(1.0, 1.0, 1.0), mitte=(0.0, 0.5, 0.0), material: str | None = None) -> Path:
    """Quader (12 Dreiecke) als GLB, Y oben, optional mit benanntem Material."""
    sx, sy, sz = (g / 2 for g in groesse)
    ecken = [(x + mitte[0], y + mitte[1], z + mitte[2]) for x in (-sx, sx) for y in (-sy, sy) for z in (-sz, sz)]
    idx = [0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 4, 5, 0, 5, 1, 2, 3, 7, 2, 7, 6, 0, 2, 6, 0, 6, 4, 1, 5, 7, 1, 7, 3]
    pos = b"".join(struct.pack("<3f", *e) for e in ecken)
    ind = b"".join(struct.pack("<H", i) for i in idx)
    lo = [min(e[i] for e in ecken) for i in range(3)]
    hi = [max(e[i] for e in ecken) for i in range(3)]
    prim = {"attributes": {"POSITION": 0}, "indices": 1}
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "Netz"}],
         "meshes": [{"primitives": [prim]}],
         "buffers": [{"byteLength": len(pos) + len(ind)}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
                         {"buffer": 0, "byteOffset": len(pos), "byteLength": len(ind)}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3", "min": lo, "max": hi},
                       {"bufferView": 1, "componentType": 5123, "count": len(idx), "type": "SCALAR"}]}
    if material:
        j["materials"] = [{"name": material, "pbrMetallicRoughness": {"baseColorFactor": [0.5, 0.2, 0.1, 1]}}]
        prim["material"] = 0
    jb = json.dumps(j).encode()
    jb += b" " * (-len(jb) % 4)
    bin_ = pos + ind
    bin_ += b"\x00" * (-len(bin_) % 4)
    gesamt = 12 + 8 + len(jb) + 8 + len(bin_)
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, gesamt) + struct.pack("<II", len(jb), 0x4E4F534A) + jb
                     + struct.pack("<II", len(bin_), 0x004E4942) + bin_)
    return pfad


def knoten(pfad) -> dict:
    """Name -> (Knoten, Elternname)."""
    j = glb._json_chunk(Path(pfad))
    nodes = j["nodes"]
    eltern = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    return {n["name"]: (n, nodes[eltern[i]]["name"] if i in eltern else None) for i, n in enumerate(nodes)}


# ---------------------------------------------------------------------------
# Spec
# ---------------------------------------------------------------------------
def test_normalisieren_ergaenzt_und_prueft():
    t = baugruppen.normalisieren({"teile": [
        {"name": "Rumpf", "art": "ki"},
        {"name": "Tür links", "art": "abgetrennt", "quelle": {"art": "box", "min": [0, 0, 0], "max": [1, 1, 1]},
         "beweglich": {"art": "scharnier", "achse": [0, 2, 0], "punkt": [1, 0, 0]}},
        {"name": "Treppe", "art": "prozedural", "baustein": "wendeltreppe", "parameter": {"hoehe": 3},
         "ersetzt": {"art": "zylinderschale", "name": "KI_Treppe"}},
    ]})
    namen = [x["name"] for x in t]
    assert namen == ["Rumpf", "Tuer_links", "Treppe"]
    assert t[1]["eltern"] == "Rumpf" and t[2]["eltern"] == "Rumpf" and t[0]["eltern"] is None
    assert t[1]["beweglich"]["achse"] == [0, 1, 0] and t[1]["beweglich"]["grenzen"] == [0, 90]
    assert t[2]["position"] == [0, 0, 0] and t[2]["drehung"] == [0, 0, 0]
    regeln = baugruppen.trennregeln(t)
    assert [(r["name"], r["aktion"]) for r in regeln] == [("Tuer_links", "abtrennen"), ("KI_Treppe", "entfernen")]


@pytest.mark.parametrize("spec, text", [
    ([{"name": "A", "art": "ki"}, {"name": "A", "art": "ki"}], "nicht eindeutig"),
    ([{"name": "A", "art": "holz"}], "unbekannt"),
    ([{"name": "Rad_wheel", "art": "ki"}], "Godot"),
    ([{"name": "T", "art": "prozedural"}], "baustein"),
    ([{"name": "T", "art": "abgetrennt", "quelle": {"art": "box"}}], "ki"),
    ([{"name": "A", "art": "ki"}, {"name": "B", "art": "prozedural", "baustein": "x", "eltern": "C"},
      {"name": "C", "art": "prozedural", "baustein": "x", "eltern": "B"}], "Kreis"),
    ([{"name": "A", "art": "ki"}, {"name": "B", "art": "prozedural", "baustein": "x", "position": {"von_trennung": "Z"}}],
     "keine Trennregel"),
    ([{"name": "A", "art": "ki", "beweglich": {"art": "drehen", "achse": [0, 0, 0], "punkt": [0, 0, 0]}}], "achse"),
    ([{"name": "A", "art": "ki", "kollision": "kugel"}], "Kollision"),
    ([], "Keine Teile"),
])
def test_normalisieren_fehler(spec, text):
    with pytest.raises(ValueError, match=text):
        baugruppen.normalisieren(spec)


def test_trennergebnis_und_positionen_aus_bg3_format(tmp_path):
    regeln = [{"name": "Tuer", "aktion": "abtrennen", "art": "box"},
              {"name": "Zapfen", "aktion": "entfernen", "art": "kugel", "punkte": [[-1, 2, 0], [1, 2, 0]], "radius": 0.2},
              {"name": "Klotz", "aktion": "entfernen", "art": "box", "min": [0, 0, 0], "max": [2, 1, 2]},
              {"name": "Relativ", "aktion": "entfernen", "art": "kugel", "punkte": [[0.5, 0.5, 0.5]], "relativ": True}]
    erg = {"rest": {"datei": str(tmp_path / "rest.glb"), "dreiecke": 10},
           "teile": [{"name": "Tuer", "datei": str(tmp_path / "Tuer.glb"), "bbox_min": [0, 0, 0], "bbox_max": [1, 2, 0.1]}],
           "regeln": [{"name": "Lose", "stuecke": [{"bbox_min": [0, 0, 0], "bbox_max": [2, 2, 2]}, {"mitte": [5, 5, 5]}]}]}
    rest, teile = baugruppen.trennen_auswerten(erg, regeln)
    assert rest == tmp_path / "rest.glb" and teile == {"Tuer": tmp_path / "Tuer.glb"}
    pos = baugruppen.trenn_positionen(erg, regeln)
    assert pos["Tuer"][0]["mitte"] == [0.5, 1.0, 0.05] and pos["Tuer"][0]["unten"] == [0.5, 0.0, 0.05]
    assert [p["mitte"] for p in pos["Zapfen"]] == [[-1, 2, 0], [1, 2, 0]]   # aus der Kugelregel
    assert pos["Klotz"][0]["oben"] == [1, 1, 1]
    assert "Relativ" not in pos                                             # relative Regeln: keine Lage
    assert [p["mitte"] for p in pos["Lose"]] == [[1, 1, 1], [5, 5, 5]]
    p = baugruppen.position_aufloesen({"von_trennung": "Zapfen", "index": 1, "anker": "mitte", "versatz": [0, -0.1, 0]},
                                      pos, "Ringoese_R")
    assert p == pytest.approx([1, 1.9, 0])
    with pytest.raises(RuntimeError, match="Nr. 2"):
        baugruppen.position_aufloesen({"von_trennung": "Zapfen", "index": 2, "anker": "mitte", "versatz": [0, 0, 0]}, pos, "X")
    with pytest.raises(RuntimeError, match="nicht"):
        baugruppen.trennen_auswerten({"rest": "r.glb", "teile": []}, regeln)


def test_wissen_findet_modellart():
    v = baugruppen.vorschlag("Runder Stahltank mit Wendeltreppe und Geländer")
    assert v["modellarten"][0]["id"] == "industrieanlage"
    assert "wendeltreppe" in v["modellarten"][0]["prozedural"]
    assert v["regeln"]
    v2 = baugruppen.vorschlag("Kleines Auto mit vier Türen")
    assert any(a["id"] == "fahrzeug" for a in v2["modellarten"])
    assert baugruppen.vorschlag("", modellart="requisite")["modellarten"][0]["id"] == "requisite"


# ---------------------------------------------------------------------------
# Zusammenbau in Blender
# ---------------------------------------------------------------------------
@braucht_blender
def test_zusammenbauen_knoten_hierarchie_gelenk_extras(tmp_path):
    rumpf = quader_glb(tmp_path / "rumpf.glb", (2, 1, 2), (0, 0.5, 0), material="Rust")
    tuer = quader_glb(tmp_path / "tuer.glb", (0.1, 0.8, 0.8), (1.05, 0.5, 0), material="Rust")   # gleiches Material
    treppe = quader_glb(tmp_path / "treppe.glb", (0.5, 1, 0.3), (0, 0.5, 0))                      # lokal, wird platziert
    erg = blender.zusammenbauen([
        {"name": "Tuer", "glb": tuer, "art": "abgetrennt", "eltern": "Rumpf",
         "beweglich": {"art": "scharnier", "achse": [0, 1, 0], "punkt": [1.05, 0, 0.4], "grenzen": [0, 70]},
         "kollision": "einfach"},
        {"name": "Rumpf", "glb": rumpf, "art": "ki", "kollision": "genau"},
        {"name": "Treppe", "glb": treppe, "art": "prozedural", "eltern": "Rumpf", "position": [0, 1, 1.5],
         "drehung": [0, 90, 0], "baustein": "gerade_treppe",
         "material": {"name": "SteelDark", "farbe": "#333333", "metall": 0.8, "rauheit": 0.5}},
    ], tmp_path / "aus.glb", wurzel="Kiste")
    assert [t["name"] for t in erg["teile"]][0] == "Rumpf" and len(erg["teile"]) == 3   # Eltern zuerst
    assert erg["dreiecke"] == 36 and all(t["dreiecke"] == 12 for t in erg["teile"])
    assert erg["materialien_zusammengelegt"] == ["Rust"]

    k = knoten(tmp_path / "aus.glb")
    assert k["Kiste"][1] is None and k["Rumpf"][1] == "Kiste"
    assert k["Treppe"][1] == "Rumpf" and k["Tuer_Gelenk"][1] == "Rumpf" and k["Tuer"][1] == "Tuer_Gelenk"
    assert k["Tuer_Kollision-convcolonly"][1] == "Tuer" and k["Rumpf_Kollision-colonly"][1] == "Rumpf"
    # Drehpunkt-Knoten liegt im Scharnier, ohne eigene Drehung
    g = k["Tuer_Gelenk"][0]
    assert g["translation"] == pytest.approx([1.05, 0, 0.4], abs=1e-5) and "rotation" not in g
    assert g["extras"]["knetomati"]["gelenk_fuer"] == "Tuer" and g["extras"]["knetomati"]["grenzen"] == [0, 70]
    # Tür behält ihre Weltlage: lokal = -Drehpunkt
    assert k["Tuer"][0].get("translation", [0, 0, 0]) == pytest.approx([-1.05, 0, -0.4], abs=1e-5)
    ex = k["Tuer"][0]["extras"]["knetomati"]
    assert ex["teil"] == "Tuer" and ex["art"] == "abgetrennt" and ex["beweglich"]["art"] == "scharnier"
    assert ex["beweglich"]["gelenk"] == "Tuer_Gelenk" and ex["umfaerbbar"] is False
    # Treppe: Lage und 90° um Y
    tr = k["Treppe"][0]
    assert tr["translation"] == pytest.approx([0, 1, 1.5], abs=1e-5)
    assert tr["rotation"] == pytest.approx([0, math.sin(math.pi / 4), 0, math.cos(math.pi / 4)], abs=1e-5)
    assert tr["extras"]["knetomati"]["baustein"] == "gerade_treppe" and tr["extras"]["knetomati"]["material"] == "SteelDark"
    assert sorted(k["Kiste"][0]["extras"]["knetomati"]["teile"]) == ["Rumpf", "Treppe", "Tuer"]
    # Materialien: Rust nur einmal, SteelDark dazu; Kollisionsknoten zählen nicht als Dreiecke
    info = glb.info(tmp_path / "aus.glb")
    assert sorted(info["materialien"]) == ["Rust", "SteelDark"]
    assert info["dreiecke"] == 36
    # gedrehte Treppe (0.5 breit, 0.3 tief): nach 90° um Y liegt sie 0.3 breit in X, 1.5±0.25 in Z
    assert info["bbox_max"][2] == pytest.approx(1.75, abs=1e-4)
    # Kollision „genau“ nutzt dasselbe Mesh (keine doppelten Daten)
    assert k["Rumpf_Kollision-colonly"][0]["mesh"] == k["Rumpf"][0]["mesh"]


@braucht_blender
def test_zusammenbauen_katalogmaterial_schlaegt_bausteinfarbe(tmp_path):
    """BG6: Bringt ein Baustein ein gleichnamiges Material ohne Platz-Daten mit (Standardfarbe), gilt die Farbe aus
    `material` (Katalog) – nicht die Bausteinfarbe. Ein Platz aus der KI-Form (mit extras) bleibt dagegen erhalten."""
    rumpf = quader_glb(tmp_path / "rumpf.glb", (2, 1, 2), (0, 0.5, 0), material="Concrete")
    oese = quader_glb(tmp_path / "oese.glb", (0.2, 0.2, 0.05), (0, 0.1, 0), material="SteelDark")  # Bausteinfarbe
    erg = blender.zusammenbauen([
        {"name": "Rumpf", "glb": rumpf, "art": "ki"},
        {"name": "Oese", "glb": oese, "art": "prozedural", "position": [0, 1, 0],
         "material": {"name": "SteelDark", "farbe": "#5c4232", "metall": 0.35, "rauheit": 0.85}},
    ], tmp_path / "aus.glb", wurzel="Segment")
    assert erg["dreiecke"] == 24
    j = glb._json_chunk(tmp_path / "aus.glb")
    m = next(x for x in j["materials"] if x["name"] == "SteelDark")
    pbr = m["pbrMetallicRoughness"]
    lin = [((c / 255 + 0.055) / 1.055) ** 2.4 for c in (0x5c, 0x42, 0x32)]
    assert pbr["baseColorFactor"][:3] == pytest.approx(lin, abs=2e-3)
    assert pbr["metallicFactor"] == pytest.approx(0.35, abs=1e-3) and pbr["roughnessFactor"] == pytest.approx(0.85, abs=1e-3)
    assert m["extras"]["knetomati"]["platz"] == "SteelDark"


@braucht_blender
def test_zusammenbauen_meldet_doppelte_namen(tmp_path):
    a = quader_glb(tmp_path / "a.glb")
    with pytest.raises(blender.BlenderFehler, match="eindeutig"):
        blender.zusammenbauen([{"name": "A", "glb": a}, {"name": "A", "glb": a}], tmp_path / "x.glb")


# ---------------------------------------------------------------------------
# Ablauf mit Ersatz-Bausteinen und Ersatz-Trennen (BG2/BG3 vertreten)
# ---------------------------------------------------------------------------
def _projekt_mit_ki_version(tmp_path, groesse=(4.0, 1.0, 1.0)):
    p = projekte.anlegen("Testwelt", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, "Betonsegment")
    n, vdir = projekte.neue_version(p, b, m)
    quader_glb(vdir / "modell.glb", groesse, (0, groesse[1] / 2, 0), material="Concrete")
    versionen.manifest_schreiben(vdir, {"modell": m, "version": n, "quelle": "ki", "eingaben": ["quellen/bild.png"],
                                        "lizenz": {"art": "eigen", "hinweise": ["Testlizenz"]}, "anweisung": "Segment"})
    return p, b, m, n


@pytest.fixture
def ersatz_motoren(monkeypatch):
    """blender.baustein (BG2) und blender.teile_trennen (BG3) durch einfache Quader ersetzen."""
    aufrufe = {"baustein": [], "trennen": []}

    def baustein(art, parameter, glb_aus, oben="+Y"):
        aufrufe["baustein"].append((art, dict(parameter)))
        h = float(parameter.get("hoehe", 0.3))
        quader_glb(Path(glb_aus), (0.2, h, 0.2), (0, h / 2, 0))
        return {"datei": str(glb_aus), "dreiecke": 12}

    def teile_trennen(glb_ein, regeln, ziel_ordner, oben="+Y", optionen=None):
        aufrufe["trennen"].append([dict(r) for r in regeln])
        z = Path(ziel_ordner)
        z.mkdir(parents=True, exist_ok=True)
        shutil.copy(glb_ein, z / "rest.glb")
        teile = []
        for r in regeln:
            if r["aktion"] == "abtrennen":
                quader_glb(z / f"{r['name']}.glb", (0.1, 0.8, 0.8), (2.05, 0.5, 0), material="Concrete")
                teile.append({"name": r["name"], "datei": str(z / f"{r['name']}.glb"),
                              "bbox_min": [2.0, 0.1, -0.4], "bbox_max": [2.1, 0.9, 0.4]})
        return {"rest": {"datei": str(z / "rest.glb")}, "teile": teile,
                "regeln": [{"name": r["name"], "aktion": r["aktion"]} for r in regeln], "warnungen": []}

    monkeypatch.setattr(blender, "baustein", baustein, raising=False)
    monkeypatch.setattr(blender, "teile_trennen", teile_trennen, raising=False)
    return aufrufe


SEGMENT_SPEC = [
    {"name": "Rumpf", "art": "ki", "kollision": "genau"},
    {"name": "Ringoese_L", "art": "prozedural", "baustein": "ringoese", "parameter": {"hoehe": 0.3},
     "ersetzt": {"name": "Zapfen", "art": "kugel", "punkte": [[-1.2, 1.0, 0.0], [1.2, 1.0, 0.0]], "radius": 0.15},
     "position": {"von_trennung": "Zapfen", "index": 0, "anker": "mitte"}, "material": "SteelDark"},
    {"name": "Ringoese_R", "art": "prozedural", "baustein": "ringoese", "parameter": {"hoehe": 0.3},
     "position": {"von_trennung": "Zapfen", "index": 1, "anker": "mitte"}, "material": "SteelDark"},
]


@braucht_blender
def test_baugruppe_bauen_betonsegment(tmp_path, ersatz_motoren):
    p, b, m, n = _projekt_mit_ki_version(tmp_path)
    erg = baugruppen.baugruppe_bauen(p, b, m, n, SEGMENT_SPEC)
    assert erg["version"] == n + 1 and erg["quell_version"] == n
    assert [r["aktion"] for r in ersatz_motoren["trennen"][0]] == ["entfernen"]
    assert [a for a, _ in ersatz_motoren["baustein"]] == ["ringoese", "ringoese"]
    vdir = Path(erg["pfad"])
    k = knoten(vdir / "modell.glb")
    assert k["Ringoese_L"][1] == "Rumpf" and k["Ringoese_R"][1] == "Rumpf" and k["Rumpf"][1] == m
    assert k["Ringoese_L"][0]["translation"] == pytest.approx([-1.2, 1.0, 0.0], abs=1e-5)
    assert k["Ringoese_R"][0]["translation"] == pytest.approx([1.2, 1.0, 0.0], abs=1e-5)
    man = versionen.manifest_lesen(vdir)
    assert man["quelle"] == "baugruppe" and man["quell_version"] == n and man["lizenz"]["hinweise"] == ["Testlizenz"]
    assert [(t["name"], t["art"], t["dreiecke"]) for t in man["teile"]] == [
        ("Rumpf", "ki", 12), ("Ringoese_L", "prozedural", 12), ("Ringoese_R", "prozedural", 12)]
    assert man["teile"][2]["position"] == pytest.approx([1.2, 1.0, 0.0])
    assert man["dreiecke"] == 36 and "SteelDark" in man["materialien"] and "Concrete" in man["materialien"]
    assert man["masse_m"] == glb.info(vdir / "modell.glb")["masse"]   # Maße ohne Kollisionsknoten (BG6)
    assert (vdir / "teile.json").is_file() and (vdir / "vorschau" / "ansicht_0.png").is_file()
    punkt = next(x for x in versionen.pruefliste(p, None, vdir) if x["punkt"] == "Teile")
    assert punkt["ok"] is True and "3 Teile" in punkt["text"]


@braucht_blender
def test_baugruppe_abgetrennt_beweglich_und_pruefliste_findet_fehler(tmp_path, ersatz_motoren):
    p, b, m, n = _projekt_mit_ki_version(tmp_path)
    spec = [{"name": "Rumpf", "art": "ki"},
            {"name": "Klappe", "art": "abgetrennt", "quelle": {"art": "box", "min": [1.9, 0, -0.5], "max": [2.2, 1, 0.5]},
             "beweglich": {"art": "scharnier", "achse": [0, 0, 1], "punkt": [2.05, 0.9, 0], "grenzen": [0, 100]},
             "kollision": "einfach"}]
    erg = baugruppen.baugruppe_bauen(p, b, m, None, spec)   # None = neueste Version
    vdir = Path(erg["pfad"])
    k = knoten(vdir / "modell.glb")
    assert k["Klappe"][1] == "Klappe_Gelenk" and k["Klappe_Gelenk"][1] == "Rumpf"
    assert k["Klappe_Gelenk"][0]["translation"] == pytest.approx([2.05, 0.9, 0], abs=1e-5)
    assert ersatz_motoren["trennen"][0][0]["aktion"] == "abtrennen"
    assert next(x for x in versionen.pruefliste(p, None, vdir) if x["punkt"] == "Teile")["ok"] is True
    # Manifest behauptet ein bewegliches Rumpf-Teil und ein fehlendes Teil -> Prüfliste schlägt an
    man = versionen.manifest_lesen(vdir)
    man["teile"][0]["beweglich"] = {"art": "drehen"}
    man["teile"].append({"name": "Rad", "art": "abgetrennt"})
    versionen.manifest_schreiben(vdir, man)
    punkt = next(x for x in versionen.pruefliste(p, None, vdir) if x["punkt"] == "Teile")
    assert punkt["ok"] is False and "Rad" in punkt["text"] and "ohne Drehpunkt: Rumpf" in punkt["text"]


def test_baugruppe_fehler_hinterlaesst_keine_version(tmp_path, ersatz_motoren, monkeypatch):
    p, b, m, n = _projekt_mit_ki_version(tmp_path)

    def kaputt(*a, **k):
        raise blender.BlenderFehler("absichtlich")
    monkeypatch.setattr(blender, "zusammenbauen", kaputt)
    with pytest.raises(blender.BlenderFehler):
        baugruppen.baugruppe_bauen(p, b, m, n, SEGMENT_SPEC)
    assert projekte.versionen_liste(projekte.modell_pfad(p, b, m)) == [n]


# ---------------------------------------------------------------------------
# Auftrag, Warteschlange, MCP
# ---------------------------------------------------------------------------
def test_auftrag_teile_json_md_und_einlesen(tmp_path):
    p = projekte.anlegen("Testwelt", "godot")["id"]
    a = auftraege.anlegen(p, {"titel": "Segment", "teile": SEGMENT_SPEC})
    assert [t["name"] for t in a["teile"]] == ["Rumpf", "Ringoese_L", "Ringoese_R"]
    md = auftraege.markdown(p, a["id"])
    assert "## Teile" in md and "Ringoese_R (prozedural)" in md
    ohne = auftraege.anlegen(p, {"titel": "Ohne"})
    assert ohne["teile"] == [] and "## Teile" not in auftraege.markdown(p, ohne["id"])
    # fremd abgelegte .md mit Teile-Block wird eingelesen
    (projekte.projekt_pfad(p) / "auftraege" / "neu.md").write_text(md.replace(f"id: {a['id']}", "id: kopie"), encoding="utf-8")
    assert auftraege.einlesen(p) == 1
    kopie = auftraege.lade(p, "kopie")
    assert kopie["teile"] == a["teile"]
    with pytest.raises(ValueError):
        auftraege.anlegen(p, {"titel": "Falsch", "teile": [{"name": "X", "art": "holz"}]})


@braucht_blender
def test_warteschlange_job_baugruppe(tmp_path, ersatz_motoren, monkeypatch):
    p, b, m, n = _projekt_mit_ki_version(tmp_path)
    monkeypatch.setattr(warteschlange.gpu, "fremde_prozesse", lambda *a, **k: [])

    class OhneComfy:
        pid = None

        def stoppen(self):
            pass
    ws = warteschlange.Warteschlange(tmp_path, comfy=OhneComfy())
    try:
        jid = ws.einreihen("baugruppe", {"projekt": p, "bereich": b, "modell": m, "quell_version": n, "teile": SEGMENT_SPEC})
        ende = time.time() + 180
        while time.time() < ende:
            j = next(x for x in ws.liste() if x["id"] == jid)
            if j["status"] in ("fertig", "fehler"):
                break
            time.sleep(0.2)
        assert j["status"] == "fertig", j
        assert j["ergebnis"]["version"] == n + 1 and len(j["ergebnis"]["teile"]) == 3
    finally:
        ws.beenden()


def test_mcp_werkzeuge_baugruppe():
    import mcp_server
    namen = {t["name"] for t in mcp_server.tools()}
    assert {"baugruppe_bauen", "baugruppen_wissen"} <= namen
    kneten = next(t for t in mcp_server.tools() if t["name"] == "kneten")
    assert "teile" in kneten["inputSchema"]["properties"]
    r = mcp_server.call_tool("baugruppe_bauen", {"projekt": "x", "bereich": "y", "modell": "z", "teile": SEGMENT_SPEC,
                                                 "nur_pruefen": True})
    daten = json.loads(r["content"][0]["text"])
    assert daten["trennregeln"][0]["name"] == "Zapfen" and daten["teile"][1]["position"]["von_trennung"] == "Zapfen"
    r = mcp_server.call_tool("baugruppe_bauen", {"projekt": "x", "bereich": "y", "modell": "z", "teile": [{"name": "A"}]})
    assert r.get("isError")
    w = json.loads(mcp_server.call_tool("baugruppen_wissen", {"text": "Fahrzeug mit Türen"})["content"][0]["text"])
    assert w["modellarten"][0]["id"] == "fahrzeug"


@braucht_blender
def test_kneten_kette_baut_baugruppe_aus_auftrag(tmp_path, ersatz_motoren, monkeypatch):
    from tests.test_motoren import FalscherComfy
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(tmp_path))
    p = projekte.anlegen("Testwelt", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, "Segment")
    a = auftraege.anlegen(p, {"titel": "Segment", "bereich": b, "modell": m, "teile": SEGMENT_SPEC})
    bild = tmp_path / "bild.png"
    bild.write_bytes(b"png")
    monkeypatch.setattr(warteschlange.gpu, "fremde_prozesse", lambda *a, **k: [])
    ws = warteschlange.Warteschlange(tmp_path, comfy=FalscherComfy(tmp_path))
    try:
        jid = ws.einreihen("kneten", {"projekt": p, "bereich": b, "modell": m, "bild": str(bild), "aufloesung": 512,
                                      "max_dreiecke": 100, "auftrag": a["id"]})
        ende = time.time() + 180
        while time.time() < ende:
            j = next(x for x in ws.liste() if x["id"] == jid)
            if j["status"] in ("fertig", "fehler"):
                break
            time.sleep(0.2)
        assert j["status"] == "fertig", j
        assert j["ergebnis"]["versionen"] == [1, 2]   # KI-Version + Baugruppe
        man = versionen.manifest_lesen(projekte.version_pfad(p, b, m, 2))
        assert man["quelle"] == "baugruppe" and [t["name"] for t in man["teile"]] == ["Rumpf", "Ringoese_L", "Ringoese_R"]
        assert auftraege.lade(p, a["id"])["status"] == "abnahme"
    finally:
        ws.beenden()
