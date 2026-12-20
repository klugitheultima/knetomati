"""Materialsystem: Katalog (Ebenen, Lernen) und Blender-Zuordnung mit synthetischer GLB."""
import json
import struct
import tomllib
from pathlib import Path

import numpy as np
import pytest

from core.dienste import _datei as d
from core.dienste import glb as glb_info
from core.dienste import materialien as mat
from core.dienste import projekte, versionen
from core.motoren import blender
from werkzeuge.blender import _farben as fb

DATEN = Path(__file__).parent / "daten"
BLENDER = pytest.mark.skipif(not blender.blender_bin(), reason="Blender nicht gefunden")


# ---------------------------------------------------------------------------
# Hilfen
# ---------------------------------------------------------------------------
def _glb_boxen(pfad: Path, boxen: list[tuple]) -> Path:
    """GLB aus geschlossenen Quadern: je Box ((x0, y0, z0), (x1, y1, z1), farbe_hex), Vertexfarbe COLOR_0 (linear)."""
    pos, col, idx = [], [], []
    ecken = [(x, y, z) for z in (0, 1) for y in (0, 1) for x in (0, 1)]
    flaechen = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4),
                (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]
    for (lo, hi, h) in boxen:
        lin = fb.srgb_zu_linear(fb.hex_zu_srgb(h))
        basis = len(pos)
        for (x, y, z) in ecken:
            pos.append((lo[0] + x * (hi[0] - lo[0]), lo[1] + y * (hi[1] - lo[1]), lo[2] + z * (hi[2] - lo[2])))
            col.append(tuple(float(c) for c in lin))
        for f in flaechen:
            idx.extend(basis + k for k in f)
    pb = np.array(pos, dtype="<f4").tobytes()
    cb = np.array(col, dtype="<f4").tobytes()
    ib = np.array(idx, dtype="<u2").tobytes()
    blob = pb + cb + ib
    n = len(pos)
    arr = np.array(pos)
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "COLOR_0": 1}, "indices": 2}]}],
         "buffers": [{"byteLength": len(blob)}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(pb)},
                         {"buffer": 0, "byteOffset": len(pb), "byteLength": len(cb)},
                         {"buffer": 0, "byteOffset": len(pb) + len(cb), "byteLength": len(ib)}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": n, "type": "VEC3",
                        "min": arr.min(0).tolist(), "max": arr.max(0).tolist()},
                       {"bufferView": 1, "componentType": 5126, "count": n, "type": "VEC3"},
                       {"bufferView": 2, "componentType": 5123, "count": len(idx), "type": "SCALAR"}]}
    jb = json.dumps(j).encode()
    jb += b" " * (-len(jb) % 4)
    blob += b"\0" * (-len(blob) % 4)
    gesamt = 12 + 8 + len(jb) + 8 + len(blob)
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, gesamt) + struct.pack("<II", len(jb), 0x4E4F534A) + jb
                     + struct.pack("<II", len(blob), 0x004E4942) + blob)
    return pfad


def _glb_quader(pfad: Path, farben_hex: list[str]) -> Path:
    """Nebeneinander stehende Einheitswürfel, je einer pro Farbe."""
    return _glb_boxen(pfad, [((i * 2.0, 0, 0), (i * 2.0 + 1, 1, 1), h) for i, h in enumerate(farben_hex)])


def _material_je_flaeche(glb: Path) -> list[tuple[str, tuple[float, float, float]]]:
    """(Materialname, Schwerpunkt in glTF-Koordinaten) je Dreieck der ausgegebenen GLB."""
    j = glb_info._json_chunk(glb)
    raw = glb.read_bytes()
    jl = struct.unpack_from("<I", raw, 12)[0]
    bin0 = 20 + jl + 8
    ergebnis = []
    for prim in j["meshes"][0]["primitives"]:
        acc = j["accessors"][prim["attributes"]["POSITION"]]
        bv = j["bufferViews"][acc["bufferView"]]
        pos = np.frombuffer(raw, "<f4", acc["count"] * 3, bin0 + bv.get("byteOffset", 0) + acc.get("byteOffset", 0)).reshape(-1, 3)
        ia = j["accessors"][prim["indices"]]
        ibv = j["bufferViews"][ia["bufferView"]]
        dt = {5123: "<u2", 5125: "<u4", 5121: "u1"}[ia["componentType"]]
        ind = np.frombuffer(raw, dt, ia["count"], bin0 + ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)).reshape(-1, 3)
        name = j["materials"][prim["material"]]["name"]
        for t in ind:
            ergebnis.append((name, tuple(pos[t].mean(0))))
    return ergebnis


# ---------------------------------------------------------------------------
# Katalog
# ---------------------------------------------------------------------------
def test_standardkatalog_laedt_und_findet_aliase():
    k = mat.laden()
    assert {"beton", "metall", "rost", "warnung", "team", "licht"} <= set(k["gruppen"])
    assert mat.finde(k, "ConcreteDark")["name"] == "BetonDunkel"
    assert mat.finde(k, "steel_dark")["name"] == "StahlDunkel"      # Schreibweise egal
    assert mat.finde(k, "Hazard")["name"] == "Warnung"
    assert mat.finde(k, "gibtsnicht") is None
    # kein Spielbezug im Programmkatalog
    text = mat.STANDARD_DATEI.read_text(encoding="utf-8")
    assert "Beispielprojekt" not in text and "Grime" not in text and "LightWarm" not in text


def test_vererbung_ueber_gruppen():
    k = mat.laden()
    stahl = mat.finde(k, "Steel")
    assert stahl["gruppe"] == "stahl"
    assert mat.wert(k, stahl, "metall") == 0.9           # aus Übergruppe „metall“
    assert mat.wert(k, mat.finde(k, "Beton"), "toleranz") == 20   # aus Übergruppe „stein“


def test_ebenen_zusammenfuehren(werkstatt_tmp):
    p = projekte.anlegen("Spiel", "dateien")["id"]
    wd = werkstatt_tmp / "daten" / "wissen"
    wd.mkdir(parents=True)
    (wd / "materialien.toml").write_text('[material.Beton]\nfarbe = "#aaaaaa"\naliase = ["Mauerwerk"]\n', encoding="utf-8")
    pd = projekte.projekt_pfad(p) / "wissen"
    pd.mkdir(exist_ok=True)
    (pd / "materialien.toml").write_text((DATEN / "materialien_beispielprojekt.toml").read_text(encoding="utf-8"), encoding="utf-8")
    k = mat.laden(p)
    beton = mat.finde(k, "Mauerwerk")                      # Alias der Werkstatt
    assert beton["name"] == "Beton" and beton["farbe"] == "#aaaaaa" and beton["ebene"] == "werkstatt"
    assert "Concrete" in beton["aliase"]                   # Alias des Programms bleibt
    assert beton["gruppe"] == "beton"                      # nicht überschriebene Felder bleiben
    assert mat.finde(k, "verschmutzung")["name"] == "Grime"      # Projekt
    assert mat.finde(k, "LightWarm")["rolle"] == "leuchtend"
    assert mat.finde(mat.laden(), "Grime") is None          # ohne Projekt nicht sichtbar
    hz = mat.platz_aufloesen(k, "Hazard")
    assert hz["farbe"] == "#d9661a" and hz["erkennung"][0]["toleranz"] == 34


def test_platz_team_ist_umfaerbbar_und_neutral():
    k = mat.laden()
    t = mat.platz_aufloesen(k, "Team")
    assert t["umfaerbbar"] == "team" and t["rolle"] == "umfaerbbar_team"
    lab = fb.hex_zu_lab(t["farbe"])
    assert abs(lab[1]) < 2 and abs(lab[2]) < 2             # neutral (grau)
    assert mat.platz_aufloesen(k, "Fraktion")["umfaerbbar"] == "fraktion"
    assert "umfaerbbar" not in mat.platz_aufloesen(k, "Steel")
    u = mat.platz_aufloesen(k, "Phantasie")
    assert u["unbekannt"] and u["erkennung"] == []


def test_plaetze_aus_auftrag():
    assert mat.plaetze_aus_auftrag({"materialplaetze": ["A", "B"]}) == ["A", "B"]
    text = "Foo.\n- Knoten Wall. Materialplätze ConcreteDark, Concrete, Steel, Team und LightWarm. Team bleibt neutral."
    assert mat.plaetze_aus_auftrag({"beschreibung": text}) == ["ConcreteDark", "Concrete", "Steel", "Team", "LightWarm"]
    assert mat.plaetze_aus_auftrag({"beschreibung": "nichts"}) == []


# ---------------------------------------------------------------------------
# Lernen
# ---------------------------------------------------------------------------
def test_lernen_farbe_alias_und_wiederfinden(werkstatt_tmp):
    p = projekte.anlegen("Spiel", "dateien")["id"]
    # Eine Farbe weit außerhalb des Bereichs wird gelernt …
    r = mat.lernen(p, "Hazard", "#e8e8e8", "Korrektur Test")
    assert r == {"art": "neu", "eintrag": "Warnung"}
    k = mat.laden(p)
    pl = mat.platz_aufloesen(k, "Hazard")
    assert any(e["farbe"] == "#e8e8e8" for e in pl["erkennung"])
    assert fb.platz_abstand(fb.hex_zu_lab("#e8e8e8"), pl)[0] < 1
    # … eine ähnliche verschmilzt, eine bekannte ändert nichts
    assert mat.lernen(p, "Hazard", "#e9e9e9")["art"] == "verschmolzen"
    assert mat.lernen(p, "Hazard", "#d9a21a")["art"] == "bekannt"
    gelernt = tomllib.loads((projekte.projekt_pfad(p) / "wissen" / "materialien_gelernt.toml").read_text(encoding="utf-8"))
    assert gelernt["material"]["Warnung"]["gelernt"][0]["anzahl"] == 2
    # Alias und neuer Eintrag
    mat.alias_ergaenzen("projekt", p, "Warnung", "Gefahrenstreifen")
    assert mat.finde(mat.laden(p), "gefahrenstreifen")["name"] == "Warnung"
    r = mat.lernen(p, "Moos", "#4a7a2a", "Korrektur Test")
    assert r["art"] == "neu"
    assert mat.finde(mat.laden(p), "Moos")["farbe"] == "#4a7a2a"
    assert mat.laden() == mat.laden(None)                   # ohne Projekt unverändert


def test_lernen_ohne_projekt_geht_in_die_werkstatt(werkstatt_tmp):
    mat.lernen(None, "Moos", "#4a7a2a", "Test")
    assert (werkstatt_tmp / "daten" / "wissen" / "materialien_gelernt.toml").is_file()


# ---------------------------------------------------------------------------
# Rechenkern (ohne Blender)
# ---------------------------------------------------------------------------
def test_farbraum_rundlauf():
    for h in ("#d9661a", "#808080", "#2f6fd0"):
        assert fb.srgb_zu_hex(fb.lab_zu_srgb(fb.hex_zu_lab(h))) == h
    assert 99 < fb.hex_zu_lab("#ffffff")[0] <= 100.1


def test_kmeans_und_zuordnung():
    rng = np.random.default_rng(0)
    cols = ["#9b9a96", "#3b3e43", "#d9661a"]
    lab = np.concatenate([fb.hex_zu_lab(h) + rng.normal(0, 0.5, (30, 3)) for h in cols])
    z, l = fb.kmeans(lab, np.ones(len(lab)), 5)
    z, l = fb.cluster_verschmelzen(z, l, np.ones(len(lab)), 7.0)
    assert len(z) == 3
    k = mat.laden()
    plaetze = [mat.platz_aufloesen(k, n) for n in ("Concrete", "SteelDark", "Hazard", "Wood")]
    erg = fb.zuordnen(z, np.full(len(z), 1 / 3), plaetze)
    assert erg["gefunden"] == [True, True, True, False]
    assert any("Wood" in w for w in erg["warnungen"])


def test_glaetten_entfernt_nur_inseln():
    labels = np.array([0, 1, 0, 0])
    nb = [np.array([1, 2]), np.array([0, 2, 3]), np.array([0, 1, 3]), np.array([1, 2])]
    neu, n = fb.glaetten(labels, nb)
    assert n == 1 and list(neu) == [0, 0, 0, 0]
    streifen = np.array([0, 1, 1, 0])
    nb2 = [np.array([1, 3]), np.array([0, 2]), np.array([1, 3]), np.array([0, 2])]
    assert fb.glaetten(streifen, nb2)[1] == 0


# ---------------------------------------------------------------------------
# Blender
# ---------------------------------------------------------------------------
FARBEN = {"Beton": "#9b9a96", "StahlDunkel": "#3b3e43", "Warnung": "#d9661a", "Team": "#2f6fd0", "Licht": "#ffd9a0"}


def _konfig(tmp: Path, namen: list[str], optionen=None) -> Path:
    k = mat.laden()
    f = tmp / "konfig.json"
    f.write_text(json.dumps({"plaetze": [mat.platz_aufloesen(k, n) for n in namen], "optionen": optionen or {}}), encoding="utf-8")
    return f


@BLENDER
def test_blender_zuordnung_namen_und_team_extras(tmp_path):
    ein = _glb_quader(tmp_path / "ein.glb", list(FARBEN.values()))
    aus = tmp_path / "aus.glb"
    erg = blender.ausfuehren("materialien.py", ein, aus, _konfig(tmp_path, ["Concrete", "SteelDark", "Hazard", "Team", "Light"]))
    zu = {z["platz"]: z for z in erg["zuordnung"]}
    assert set(zu) == {"Concrete", "SteelDark", "Hazard", "Team", "Light"}
    for z in zu.values():
        assert z["gefunden"] and z["flaechen"] == 12 and abs(z["anteil"] - 0.2) < 0.01
    assert erg["warnungen"] == []
    assert zu["Hazard"]["farbe_mittel"] == "#d9661a" or fb.abstand(fb.hex_zu_lab(zu["Hazard"]["farbe_mittel"]), fb.hex_zu_lab("#d9661a")) < 2
    assert zu["Team"]["umfaerbbar"] == "team"

    info = glb_info.info(aus)
    assert sorted(info["materialien"]) == ["Concrete", "Hazard", "Light", "SteelDark", "Team"]
    assert info["dreiecke"] == 60
    j = glb_info._json_chunk(aus)
    ex = {m["name"]: m for m in j["materials"]}
    assert ex["Team"]["extras"]["knetomati"]["umfaerbbar"] == "team"
    assert ex["Team"]["extras"]["knetomati"]["blankofarbe"] == "#c8c8c8"
    assert "umfaerbbar" not in ex["Concrete"]["extras"]["knetomati"]
    assert ex["Concrete"]["extras"]["knetomati"]["gruppe"] == "beton"
    # Blankofarbe: Team ist neutral grau, nicht blau
    team_farbe = ex["Team"]["pbrMetallicRoughness"]["baseColorFactor"][:3]
    assert max(team_farbe) - min(team_farbe) < 0.02
    assert ex["Light"].get("emissiveFactor") and max(ex["Light"]["emissiveFactor"]) > 0.5
    # Vertexfarben sind standardmäßig entfernt (sonst färbt COLOR_0 die Materialfarbe um)
    assert all("COLOR_0" not in p["attributes"] for m in j["meshes"] for p in m["primitives"])
    # Jede Primitive hängt an genau einem benannten Material
    assert len(j["meshes"][0]["primitives"]) == 5


@BLENDER
def test_blender_fehlender_platz_gibt_warnung(tmp_path):
    # (siehe auch test_blender_leerer_platz_steht_in_der_glb)
    ein = _glb_quader(tmp_path / "ein.glb", ["#9b9a96", "#3b3e43"])
    erg = blender.ausfuehren("materialien.py", ein, tmp_path / "aus.glb", _konfig(tmp_path, ["Concrete", "SteelDark", "Hazard"]))
    zu = {z["platz"]: z for z in erg["zuordnung"]}
    assert zu["Hazard"]["gefunden"] is False and zu["Hazard"]["flaechen"] == 0
    assert any("Hazard" in w and "nicht gefunden" in w for w in erg["warnungen"])
    assert zu["Concrete"]["flaechen"] == 12 and zu["SteelDark"]["flaechen"] == 12


@BLENDER
def test_blender_leerer_platz_steht_in_der_glb(tmp_path):
    """Ein Platz ohne Fläche wird trotzdem als (leeres) Material angelegt, umfärbbare mit extras."""
    ein = _glb_quader(tmp_path / "ein.glb", ["#9b9a96", "#3b3e43"])
    aus = tmp_path / "aus.glb"
    erg = blender.ausfuehren("materialien.py", ein, aus, _konfig(tmp_path, ["Concrete", "SteelDark", "Hazard", "Team", "Light"]))
    assert any("Hazard" in w and "nicht gefunden" in w for w in erg["warnungen"])
    j = glb_info._json_chunk(aus)
    ex = {m["name"]: m for m in j["materials"]}
    assert set(ex) == {"Concrete", "SteelDark", "Hazard", "Team", "Light"}
    assert ex["Hazard"]["extras"]["knetomati"]["leer"] is True and "leer" not in ex["Concrete"]["extras"]["knetomati"]
    assert ex["Team"]["extras"]["knetomati"]["umfaerbbar"] == "team"
    assert ex["Light"]["emissiveFactor"] and ex["Light"]["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"] > 1
    assert sorted(glb_info.info(aus)["materialien"]) == sorted(ex)
    assert glb_info.info(aus)["dreiecke"] == 24      # die GLB ist weiter ladbar, keine Geometrie dazugekommen


@BLENDER
def test_blender_vertexfarben_behalten(tmp_path):
    ein = _glb_quader(tmp_path / "ein.glb", ["#9b9a96", "#d9661a"])
    aus = tmp_path / "aus.glb"
    blender.ausfuehren("materialien.py", ein, aus, _konfig(tmp_path, ["Concrete", "Hazard"], {"vertexfarben": "behalten"}))
    j = glb_info._json_chunk(aus)
    assert all("COLOR_0" in p["attributes"] for m in j["meshes"] for p in m["primitives"])


@BLENDER
def test_materialien_anwenden_neue_version_und_manifest(werkstatt_tmp):
    p = projekte.anlegen("Spiel", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, "Anlage")
    n, vd = projekte.neue_version(p, b, m)
    _glb_quader(vd / "modell.glb", list(FARBEN.values()))
    versionen.manifest_schreiben(vd, {"modell": m, "version": n, "quelle": "ki", "materialien": ["Material_0"],
                                      "lizenz": {"art": "eigen"}, "status": "abnahme"})
    wd = projekte.projekt_pfad(p) / "wissen"
    wd.mkdir(exist_ok=True)
    (wd / "materialien.toml").write_text('[material.Grime]\ngruppe = "schmutz"\nfarbe = "#2e2a26"\n', encoding="utf-8")
    r = mat.materialien_anwenden(p, b, m, n, ["Concrete", "SteelDark", "Hazard", "Team", "Light", "Phantasie"])
    assert r["version"] == n + 1 and r["quelle_version"] == n
    v2 = projekte.version_pfad(p, b, m, n + 1)
    assert (v2 / "modell.glb").is_file() and (v2 / "materialzuordnung.json").is_file()
    assert (projekte.version_pfad(p, b, m, n) / "modell.glb").is_file()       # Quelle bleibt unberührt
    man = versionen.manifest_lesen(v2)
    assert man["version"] == n + 1 and man["lizenz"] == {"art": "eigen"}
    assert "Team" in man["materialien"] and man["materialzuordnung"]["umfaerbbar"] == {"Team": "team"}
    assert man["materialzuordnung"]["quelle_version"] == n
    assert man["dateien"]["modell.glb"] == d.sha256_datei(v2 / "modell.glb")
    assert any("Phantasie" in w for w in r["warnungen"])
    # Unbekannter Platz: Warnung, nichts bricht ab; ohne gefundene Farbe kein Skelett im Katalog
    assert glb_info.info(v2 / "modell.glb")["dreiecke"] == 60


def test_programm_katalog_nicht_beschreibbar():
    with pytest.raises(ValueError):
        mat.gelernt_datei("programm")


# ---------------------------------------------------------------------------
# Geometrie als Merkmal
# ---------------------------------------------------------------------------
GRAU = "#929498"   # liegt zwischen Beton (#9b9a96) und Stahl (#8a9099): nur die Form kann hier entscheiden


def test_katalog_geometriehinweise_werden_durchgereicht():
    k = mat.laden()
    stahl = mat.platz_aufloesen(k, "Steel")
    assert stahl["bevorzugt_duenn"] is True                       # aus Gruppe „stahl“
    assert mat.platz_aufloesen(k, "Concrete")["flaechig"] is True  # aus Übergruppe „stein“
    assert mat.platz_aufloesen(k, "ConcreteDark")["hoehe"] == [0.0, 0.4]
    assert "bevorzugt_duenn" not in mat.platz_aufloesen(k, "Hazard")   # abwärtskompatibel: nichts gesetzt
    assert fb.hinweise(mat.platz_aufloesen(k, "Hazard")) == {}


def test_geo_passung_und_kosten():
    duenn = np.array([1.0, 0.0])
    hoehe = np.array([0.95, 0.05])
    nz = np.array([1.0, -1.0])
    k = fb.geo_passung({"duenn": True, "gewicht": 1.0}, duenn, hoehe, nz)
    assert k[0] < 0 < k[1]
    k = fb.geo_passung({"hoehe": (0.0, 0.15), "gewicht": 1.0}, duenn, hoehe, nz)
    assert k[1] < 0 < k[0]
    k = fb.geo_passung({"normale": "oben", "gewicht": 1.0}, duenn, hoehe, nz)
    assert k[0] < 0 < k[1]
    assert not fb.geo_passung({}, duenn, hoehe, nz).any()
    # Farbe bleibt Hauptmerkmal: Ein deutlich näherer Platz gewinnt trotz schlechter Geometrie
    zuo = {"norm": np.array([[0.2, 1.6]]), "eigen": []}
    pl = [{}, {"bevorzugt_duenn": True}]
    kosten = fb.flaechen_kosten(np.array([0]), zuo, pl, np.array([1.0]), np.array([0.5]), np.array([0.0]))
    assert kosten.argmin(1)[0] == 0
    zuo = {"norm": np.array([[0.5, 0.6]]), "eigen": []}     # knapp: Geometrie entscheidet
    kosten = fb.flaechen_kosten(np.array([0]), zuo, pl, np.array([1.0]), np.array([0.5]), np.array([0.0]))
    assert kosten.argmin(1)[0] == 1


def test_inseln_und_bereiche():
    # Zwei getrennte Dreiecke-Paare: Flächen 0,1 teilen Eckpunkt 1; Flächen 2,3 teilen Eckpunkt 7
    sw = np.array([0, 1, 2, 1, 3, 4, 5, 6, 7, 9, 8, 7])
    von = np.repeat(np.arange(4), 3)
    ins = fb.inseln(sw, von, 4)
    assert ins[0] == ins[1] and ins[2] == ins[3] and ins[0] != ins[2]
    nb = [np.array([1]), np.array([0, 2]), np.array([1, 3]), np.array([2])]
    n = np.array([[0, 0, 1], [0, 0, 1], [1, 0, 0], [1, 0, 0]], dtype=float)   # Knick 90° zwischen 1 und 2
    b = fb.bereiche(nb, n, 40.0)
    assert b[0] == b[1] and b[2] == b[3] and b[0] != b[2]
    assert len(set(fb.bereiche(nb, n, 100.0))) == 1


def test_bereich_mehrheit_ersetzt_flecken_aber_nicht_andere_farben():
    n = 12
    lab = np.tile(fb.hex_zu_lab("#6a3626"), (n, 1))
    labels = np.zeros(n, dtype=int)
    labels[[2, 5, 9]] = 1                         # Flecken eines farblich verwandten Materials
    lab[[2, 5, 9]] = fb.hex_zu_lab("#4a2a20")
    labels[11] = 2                                 # ganz andere Farbe (Warnstreifen) im selben Bereich
    lab[11] = fb.hex_zu_lab("#d9661a")
    kosten = np.zeros((n, 3))
    kosten[:, 1:] = 1.0
    kosten[11] = [1.0, 1.0, 0.0]
    gruppen = np.zeros(n, dtype=int)
    neu, geaendert, gr = fb.bereich_mehrheit(gruppen, kosten, labels, lab, np.ones(n))
    assert list(neu[:11]) == [0] * 11 and neu[11] == 2 and geaendert == 3 and gr == 1
    # geschützte (dünne) Flächen bleiben
    schuetz = np.zeros(n, dtype=bool)
    schuetz[5] = True
    neu, _, _ = fb.bereich_mehrheit(gruppen, kosten, labels, lab, np.ones(n), schuetz)
    assert neu[5] == 1 and neu[2] == 0


def _zaehle(glb, name, filter_=lambda p: True):
    return sum(1 for m, p in _material_je_flaeche(glb) if m == name and filter_(p))


@BLENDER
def test_blender_stangen_gleicher_farbe_werden_steel(tmp_path):
    """Quader-Rumpf plus dünne Stangen in derselben Farbe: Rumpf Concrete, Stangen Steel (dünn)."""
    boxen = [((0, 0, 0), (4, 4, 4), GRAU)]
    for i in range(4):
        boxen.append(((5 + i * 0.6, 0, 0), (5.05 + i * 0.6, 0.05, 4), GRAU))
    ein = _glb_boxen(tmp_path / "ein.glb", boxen)
    aus = tmp_path / "aus.glb"
    erg = blender.ausfuehren("materialien.py", ein, aus, _konfig(tmp_path, ["Concrete", "Steel"]))
    zu = {z["platz"]: z for z in erg["zuordnung"]}
    assert zu["Concrete"]["flaechen"] == 12 and zu["Steel"]["flaechen"] == 48
    flaechen = _material_je_flaeche(aus)
    assert all(m == "Steel" for m, p in flaechen if p[0] > 4.5)      # alle Stangenflächen
    assert all(m == "Concrete" for m, p in flaechen if p[0] < 4.5)


@BLENDER
def test_blender_platte_oben_per_hoehenhinweis(tmp_path):
    """Gleiche Farbe, gleiche Dicke: nur der Höhen-Hinweis legt die obere Platte auf Steel."""
    ein = _glb_boxen(tmp_path / "ein.glb", [((0, 0, 0), (4, 4, 3), GRAU), ((0, 0, 3), (4, 4, 4), GRAU)])
    k = mat.laden()
    concrete = mat.platz_aufloesen(k, "Concrete")
    steel = mat.platz_aufloesen(k, "Steel")
    steel.pop("bevorzugt_duenn")
    steel["hoehe"] = [0.9, 1.0]
    steel["normale"] = "oben"
    konf = tmp_path / "k.json"
    konf.write_text(json.dumps({"plaetze": [concrete, steel], "optionen": {}}), encoding="utf-8")
    aus = tmp_path / "aus.glb"
    blender.ausfuehren("materialien.py", ein, aus, konf)
    # glTF: Y oben. Deckfläche der Platte (y = 4) -> Steel; Seiten des Rumpfs (y < 2.5) -> Concrete
    assert _zaehle(aus, "Steel", lambda p: p[1] > 3.9) >= 2
    assert _zaehle(aus, "Concrete", lambda p: p[1] < 2.5) >= 10


@BLENDER
def test_blender_ergebnis_meldet_bereiche_und_geometrie(tmp_path):
    ein = _glb_boxen(tmp_path / "ein.glb", [((0, 0, 0), (4, 4, 4), GRAU)])
    erg = blender.ausfuehren("materialien.py", ein, tmp_path / "a.glb", _konfig(tmp_path, ["Concrete", "Steel"]))
    b = erg["bereiche"]
    assert b["geometrie"] is True and b["inseln"] == 1 and b["anzahl"] == 6    # sechs Seiten, je 90° Knick
    erg = blender.ausfuehren("materialien.py", ein, tmp_path / "b.glb", _konfig(tmp_path, ["Concrete", "Steel"], {"geometrie": False}))
    assert erg["bereiche"]["geometrie"] is False and erg["bereiche"]["flaechen_bereich"] == 0
