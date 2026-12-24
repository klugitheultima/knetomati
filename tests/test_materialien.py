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


# ---------------------------------------------------------------------------
# MAT3: Einbau (Auftrag, Kette, Prüfliste, Fläche lernen)
# ---------------------------------------------------------------------------
def test_auftrag_materialplaetze_json_md_und_lesen(werkstatt_tmp):
    from core.dienste import auftraege
    p = projekte.anlegen("Spiel", "dateien")["id"]
    a = auftraege.anlegen(p, {"titel": "Mauer", "materialplaetze": ["Concrete", "Steel", "Team", "Team"]})
    assert a["materialplaetze"] == ["Concrete", "Steel", "Team"]
    assert auftraege.lade(p, a["id"])["materialplaetze"] == ["Concrete", "Steel", "Team"]
    md = auftraege.markdown(p, a["id"])
    assert "## Vorgaben" in md and "- materialplaetze: Concrete, Steel, Team" in md
    daten = auftraege._parse_md(md, "x")
    assert daten["materialplaetze"] == ["Concrete", "Steel", "Team"]
    assert mat.plaetze_aus_auftrag(a) == ["Concrete", "Steel", "Team"]
    # Text statt Liste, und ein fremd abgelegter Auftrag mit der Zeile
    assert auftraege.anlegen(p, {"titel": "T2", "materialplaetze": "A, B und C"})["materialplaetze"] == ["A", "B", "C"]
    wurzel = projekte.projekt_pfad(p) / "auftraege"
    (wurzel / "fremd.md").write_text("# Turm\n\n## Was\n\nEin Turm.\n\n## Vorgaben\n\n- materialplaetze: Stone, LightWarm\n", encoding="utf-8")
    assert auftraege.einlesen(p) == 1
    assert auftraege.lade(p, "turm")["materialplaetze"] == ["Stone", "LightWarm"]
    # ohne Plätze keine Zeile, Freitext-Fallback bleibt
    b = auftraege.anlegen(p, {"titel": "Leer", "beschreibung": "Materialplätze X, Y und Z."})
    assert b["materialplaetze"] == [] and "materialplaetze" not in auftraege.markdown(p, b["id"])
    assert mat.plaetze_aus_auftrag(b) == ["X", "Y", "Z"]


def test_mcp_kneten_und_auftrag_anlegen_nehmen_materialplaetze(tmp_path):
    import mcp_server
    bild = tmp_path / "b.png"
    bild.write_bytes(b"\x89PNG\r\n")
    pids = {t["name"]: t for t in mcp_server.tools()}
    assert "materialplaetze" in pids["kneten"]["inputSchema"]["properties"]
    assert "materialplaetze" in pids["auftrag_anlegen"]["inputSchema"]["properties"]
    r = mcp_server.call_tool("kneten", {"bild": str(bild), "materialplaetze": ["Concrete", "Team"]})
    info = json.loads(r["content"][0]["text"])
    from core.dienste import auftraege
    assert auftraege.lade(info["projekt"], info["auftrag"])["materialplaetze"] == ["Concrete", "Team"]
    r = mcp_server.call_tool("auftrag_anlegen", {"projekt": info["projekt"], "titel": "Wand", "materialplaetze": ["Steel"]})
    assert json.loads(r["content"][0]["text"])["materialplaetze"] == ["Steel"]


def _version_mit_farben(p, b, m, farben=None):
    n, vd = projekte.neue_version(p, b, m)
    _glb_quader(vd / "modell.glb", farben or list(FARBEN.values()))
    versionen.manifest_schreiben(vd, {"modell": m, "version": n, "quelle": "ki", "materialien": ["Material_0"],
                                      "lizenz": {"art": "eigen"}, "status": "abnahme"})
    return n, vd


def test_farbe_der_flaeche_aus_der_quellversion(werkstatt_tmp):
    p = projekte.anlegen("Spiel", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, "Anlage")
    n, vd = _version_mit_farben(p, b, m)
    for i, h in enumerate(FARBEN.values()):   # Würfel i steht bei x = 2 i .. 2 i + 1
        ist = mat.farbe_der_flaeche(p, b, m, n, (i * 2.0 + 0.5, 0.5, 1.0))
        assert fb.abstand(fb.hex_zu_lab(ist), fb.hex_zu_lab(h)) < 1.5, (i, ist, h)
    # Punkt etwas neben dem Modell: nächste Fläche gilt
    assert fb.abstand(fb.hex_zu_lab(mat.farbe_der_flaeche(p, b, m, n, (0.5, 1.2, 0.5))), fb.hex_zu_lab(FARBEN["Beton"])) < 1.5
    # Version mit Verweis auf die Quelle: neue Version ohne Vertexfarben findet die Farbe trotzdem
    n2, vd2 = projekte.neue_version(p, b, m)
    shutil_kopie = (vd / "modell.glb").read_bytes()
    (vd2 / "modell.glb").write_bytes(shutil_kopie)   # Platzhalter ohne Bedeutung
    versionen.manifest_schreiben(vd2, {"modell": m, "version": n2, "materialzuordnung": {"quelle_version": n, "plaetze": ["A"]}})
    assert mat.farbquelle(p, b, m, n2) == (n, vd / "modell.glb")
    assert fb.abstand(fb.hex_zu_lab(mat.farbe_der_flaeche(p, b, m, n2, (0.5, 0.5, 1.0))), fb.hex_zu_lab(FARBEN["Beton"])) < 1.5


def test_pruefliste_materialplaetze(werkstatt_tmp):
    from core.dienste import auftraege
    p = projekte.anlegen("Spiel", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, "Anlage")
    n, vd = _version_mit_farben(p, b, m)
    punkt = lambda a: next((x for x in versionen.pruefliste(p, a, vd) if x["punkt"] == "Materialplätze"), None)
    assert punkt(None) is None                                           # nichts verlangt: kein Punkt
    a = auftraege.anlegen(p, {"titel": "Anlage", "bereich": b, "modell": m, "materialplaetze": ["Concrete", "Hazard", "Team"]})
    x = punkt(a)
    assert x["ok"] is False and "noch keinem Material" in x["text"]      # verlangt, aber nicht angewendet
    versionen.manifest_aendern(vd, materialzuordnung={"plaetze": ["Concrete", "Hazard", "Team"], "nicht_gefunden": ["Hazard", "Team"],
                                                      "umfaerbbar": {"Team": "team"}, "warnungen": ["„Hazard“ nicht gefunden …"]})
    x = punkt(a)
    assert x["ok"] is False and "nicht gefunden: Hazard" in x["text"] and "Team" in x["text"] and "umfärbbar" in x["text"]
    versionen.manifest_aendern(vd, materialzuordnung={"plaetze": ["Concrete", "Hazard", "Team"], "nicht_gefunden": ["Team"],
                                                      "umfaerbbar": {"Team": "team"}, "warnungen": []})
    x = punkt(a)
    assert x["ok"] is True and "leer, aber umfärbbar: Team" in x["text"]  # leerer Team-Platz ist in Ordnung
    versionen.manifest_aendern(vd, materialzuordnung={"plaetze": ["Concrete"], "fehler": True, "warnungen": ["Materialien nicht angewendet: x"]})
    assert punkt(a)["ok"] is False


def test_uebersicht_und_lernen_ablauf_ohne_blender(werkstatt_tmp):
    p = projekte.anlegen("Spiel", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, "Anlage")
    n, vd = _version_mit_farben(p, b, m)
    assert mat.uebersicht(p, b, m, n) is None
    versionen.manifest_aendern(vd, materialzuordnung={"plaetze": ["Concrete", "Team"], "anteile": {"Concrete": 0.9, "Team": 0.0},
                                                      "nicht_gefunden": ["Team"], "umfaerbbar": {"Team": "team"}, "warnungen": ["w"]})
    u = mat.uebersicht(p, b, m, n)
    assert [x["platz"] for x in u["plaetze"]] == ["Concrete", "Team"] and u["plaetze"][0]["anteil"] == 0.9
    assert u["plaetze"][1]["umfaerbbar"] == "team" and u["plaetze"][1]["gefunden"] is False and u["kann_lernen"]
    # „Diese Fläche = Team“: Farbe holen, lernen -> Platz erkennt die Farbe danach
    farbe = mat.farbe_der_flaeche(p, b, m, n, (6.5, 0.5, 1.0))   # Würfel 3 = Blau
    assert mat.lernen(p, "Team", farbe, "fläche gewählt")["art"] == "bekannt"   # Team kennt Blau schon
    r = mat.lernen(p, "Wachturm", farbe, "fläche gewählt")                      # unbekannter Platz: neuer Eintrag
    assert r["art"] == "neu"
    kat = mat.laden(p)
    assert fb.platz_abstand(fb.hex_zu_lab(farbe), mat.platz_aufloesen(kat, "Wachturm"))[0] < 1.0


@BLENDER
def test_anwenden_auf_datei_kern_und_materialien_anwenden_bleibt(werkstatt_tmp, tmp_path):
    p = projekte.anlegen("Spiel", "dateien")["id"]
    ein = _glb_quader(tmp_path / "ein.glb", list(FARBEN.values()))
    aus = tmp_path / "aus.glb"
    erg = mat.anwenden_auf_datei(p, ein, aus, ["Concrete", "SteelDark", "Hazard", "Team", "Light"])
    assert aus.is_file() and {z["platz"] for z in erg["zuordnung"]} == {"Concrete", "SteelDark", "Hazard", "Team", "Light"}
    f = mat.manifest_felder(erg, ["Concrete"], 3, glb_info.info(aus)["materialien"], "modell_farben.glb")
    assert f["materialzuordnung"]["quelle_version"] == 3 and f["materialzuordnung"]["quelle_datei"] == "modell_farben.glb"


@BLENDER
def test_debug_ansicht_im_cache_nicht_in_der_version(werkstatt_tmp):
    p = projekte.anlegen("Spiel", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, "Anlage")
    n, vd = _version_mit_farben(p, b, m)
    r1 = mat.materialien_anwenden(p, b, m, n, ["Concrete", "SteelDark", "Hazard", "Team", "Light"])
    dbg = mat.debug_ansicht(p, b, m, r1["version"])
    assert Path(dbg["pfad"]).is_file() and str(werkstatt_tmp) in dbg["pfad"] and "cache" in dbg["pfad"]
    assert "Team" in dbg["legende"] and dbg["legende"]["Team"] == "#ff00ff"
    assert not list(projekte.version_pfad(p, b, m, r1["version"]).glob("*debug*"))
    assert mat.debug_ansicht(p, b, m, r1["version"]) == dbg   # zweiter Aufruf aus dem Zwischenspeicher
    # Die neue Version hat Quelle = Version n; „Fläche lernen“ geht weiter über die Quelle
    assert mat.farbquelle(p, b, m, r1["version"]) == (n, vd / "modell.glb")
    u = mat.uebersicht(p, b, m, r1["version"])
    assert u["angewendet"] and u["kann_lernen"] and {x["platz"] for x in u["plaetze"]} == {"Concrete", "SteelDark", "Hazard", "Team", "Light"}
    assert any(x["farbe"].startswith("#") and x["anteil"] > 0 for x in u["plaetze"])


# ---------------------------------------------------------------------------
# Glättung kleiner Inseln, Mehrheit je Teil, Bereichsregeln, Farben aus anderer Datei
# ---------------------------------------------------------------------------
def _gitter(n=4):
    """n×n Quadrate (je zwei Dreiecke) in der Ebene z = 0: (pos, schleifen_vertex, von, start, nf)."""
    pos = np.array([(x, y, 0) for y in range(n + 1) for x in range(n + 1)], float)
    tri = []
    for y in range(n):
        for x in range(n):
            a = y * (n + 1) + x
            tri += [(a, a + 1, a + n + 2), (a, a + n + 2, a + n + 1)]
    tri = np.array(tri)
    nf = len(tri)
    return pos, tri.reshape(-1), np.repeat(np.arange(nf), 3), np.arange(nf) * 3, nf


def test_flaechen_kanten_mit_laenge():
    pos, vi, von, st, nf = _gitter(4)
    fa, fbb, ln = fb.flaechen_kanten(pos, vi, von, st, nf)
    assert len(fa) == 40 and np.all(fa < fbb)                       # 16 Diagonalen + 24 Gitterkanten innen
    assert np.isclose(ln.min(), 1.0) and np.isclose(ln.max(), np.sqrt(2))


def test_kleine_insel_geht_an_den_nachbarn_mit_der_laengsten_grenze():
    labels = np.array([0, 1, 2])
    flaeche = np.array([10.0, 10.0, 0.1])
    fa, fbb = np.array([0, 1]), np.array([2, 2])
    neu, f, n = fb.kleine_inseln_aufloesen(labels, fa, fbb, np.array([3.0, 1.0]), flaeche, min_anteil=0.05)
    assert neu.tolist() == [0, 1, 0] and f == 1 and n == 1
    neu, *_ = fb.kleine_inseln_aufloesen(labels, fa, fbb, np.array([1.0, 3.0]), flaeche, min_anteil=0.05)
    assert neu.tolist() == [0, 1, 1]
    # absolute Mindestfläche wirkt genauso, große Inseln bleiben
    neu, *_ = fb.kleine_inseln_aufloesen(labels, fa, fbb, np.array([3.0, 1.0]), flaeche, min_flaeche=0.5)
    assert neu.tolist() == [0, 1, 0]
    # fest (Bereichsregel) bleibt
    neu, f, _ = fb.kleine_inseln_aufloesen(labels, fa, fbb, np.array([3.0, 1.0]), flaeche, min_anteil=0.05,
                                           fest=np.array([False, False, True]))
    assert neu.tolist() == [0, 1, 2] and f == 0
    # Standard ohne Schwelle: nichts passiert
    assert fb.kleine_inseln_aufloesen(labels, fa, fbb, np.array([3.0, 1.0]), flaeche)[1] == 0


def test_kleine_insel_farbschutz_und_kein_tauschen():
    labels = np.array([0, 1, 2])
    flaeche = np.array([10.0, 10.0, 0.1])
    fa, fbb, ln = np.array([0, 1]), np.array([2, 2]), np.array([3.0, 1.0])
    lab = np.array([[50.0, 0, 0], [50.0, 40, 0], [50.0, 40, 2]])     # Fleck hat die Farbe von 1, nicht von 0
    neu, *_ = fb.kleine_inseln_aufloesen(labels, fa, fbb, ln, flaeche, min_anteil=0.05, lab=lab, verwandt=12.0)
    assert neu.tolist() == [0, 1, 1]                                  # längere Grenze zu 0, aber Farbe passt nur zu 1
    lab[2] = [50.0, -60, 60]                                          # ganz andere Farbe (Licht): bleibt
    neu, f, _ = fb.kleine_inseln_aufloesen(labels, fa, fbb, ln, flaeche, min_anteil=0.05, lab=lab, verwandt=12.0)
    assert neu.tolist() == [0, 1, 2] and f == 0
    # zwei kleine Nachbarinseln tauschen nicht, beide gehen an den großen Nachbarn
    labels = np.array([0, 1, 2])
    flaeche = np.array([10.0, 0.1, 0.1])
    neu, *_ = fb.kleine_inseln_aufloesen(labels, np.array([1, 0, 0]), np.array([2, 1, 2]), np.array([5.0, 1.0, 1.0]),
                                         flaeche, min_anteil=0.05)
    assert neu.tolist() == [0, 0, 0]


def test_kleine_inseln_anteil_am_teil():
    """Teil-Modus: zählt der Anteil des Materials am Teil; Kanten zwischen Teilen zählen nicht."""
    labels = np.array([0, 1, 1, 1])
    flaeche = np.array([6.0, 3.0, 1.0, 5.0])
    teile = np.array([0, 0, 0, 1])
    fa, fbb, ln = np.array([0, 0, 1, 0]), np.array([1, 2, 2, 3]), np.array([1.0, 1.0, 1.0, 9.0])
    neu, f, _ = fb.kleine_inseln_aufloesen(labels, fa, fbb, ln, flaeche, teile=teile, teil_anteil=0.5)
    assert neu.tolist() == [0, 0, 0, 1] and f == 2                    # 40 % im Teil 0 -> weg; Teil 1 bleibt
    neu, f, _ = fb.kleine_inseln_aufloesen(labels, fa, fbb, ln, flaeche, teile=teile, teil_anteil=0.3)
    assert f == 0


def test_kleine_inseln_im_gitter():
    pos, vi, von, st, nf = _gitter(4)
    fa, fbb, ln = fb.flaechen_kanten(pos, vi, von, st, nf)
    labels = np.zeros(nf, int)
    labels[16:] = 1                    # obere Hälfte Material 1
    labels[[10, 11]] = 2               # Fleck im unteren Teil
    labels[[30]] = 0                   # Sprenkel oben
    neu, f, n = fb.kleine_inseln_aufloesen(labels, fa, fbb, ln, np.full(nf, 0.5), min_anteil=0.1)
    assert neu[:16].tolist() == [0] * 16 and neu[16:].tolist() == [1] * 16 and f == 3


def test_teil_mehrheit():
    teile = np.array([0, 0, 0, 1, 1])
    labels = np.array([0, 0, 1, 1, 2])
    a = np.ones(5)
    neu, f, n = fb.teil_mehrheit(teile, labels, a)
    assert neu.tolist() == [0, 0, 0, 1, 1] and f == 2 and n == 2
    neu, f, n = fb.teil_mehrheit(teile, labels, a, min_anteil=0.6)
    assert neu.tolist() == [0, 0, 0, 1, 2] and n == 1
    neu, *_ = fb.teil_mehrheit(teile, labels, a, fest=np.array([False, False, True, False, False]))
    assert neu[2] == 1


def test_bereichsregeln_pruefen():
    bmin, bmax = [0, 0, 0], [4, 2, 1]
    with pytest.raises(ValueError, match="Platz"):
        fb.bereichsregeln_vorbereiten([{"platz": "Gold", "art": "box", "min": [0, 0, 0], "max": [1, 1, 1]}], ["Concrete"], bmin, bmax)
    with pytest.raises(ValueError, match="Art"):
        fb.bereichsregeln_vorbereiten([{"platz": "Concrete", "art": "lose_teile"}], ["Concrete"], bmin, bmax)
    with pytest.raises(ValueError, match="platz"):
        fb.bereichsregeln_vorbereiten([{"art": "box", "min": [0, 0, 0], "max": [1, 1, 1]}], ["Concrete"], bmin, bmax)
    with pytest.raises(ValueError, match="max"):
        fb.bereichsregeln_vorbereiten([{"platz": "Concrete", "art": "box", "min": [1, 1, 1], "max": [0, 0, 0]}], ["Concrete"], bmin, bmax)
    assert fb.bereichsregeln_vorbereiten([], ["Concrete"], bmin, bmax) == []


def test_bereichsregeln_zonen_reihenfolge_richtung_relativ():
    plaetze = ["Concrete", "Steel", "Team"]
    P = np.array([[0.5, 0.5, 0.5], [1.5, 0.5, 0.5], [2.5, 0.5, 0.5], [3.5, 1.9, 0.5], [3.5, 0.5, 0.5]])
    N = np.array([[0, 1, 0], [0, 1, 0], [0, 0, 1], [0, 1, 0], [1, 0, 0]], float)
    A = np.ones(5)
    bmin, bmax = [0, 0, 0], [4, 2, 1]
    regeln = fb.bereichsregeln_vorbereiten([
        {"name": "links", "platz": "steel", "art": "box", "min": [0, 0, 0], "max": [2, 2, 1]},          # Groß/klein egal
        {"name": "mitte", "platz": "Team", "art": "box", "min": [1, 0, 0], "max": [3, 2, 1],
         "richtung": [0, 1, 0], "winkel": 30},                                                             # nur nach oben
        {"name": "oben_rechts", "platz": "Concrete", "art": "box", "relativ": True, "min": [0.75, 0.75, 0], "max": [1, 1, 1],
         "ohne": [{"art": "box", "min": [3, 0, 0], "max": [4, 1, 1]}]},
        {"name": "nichts", "platz": "Team", "art": "kugel", "punkte": [[9, 9, 9]], "radius": 0.1},
    ], plaetze, bmin, bmax)
    platz, bericht = fb.bereichsregeln_anwenden(regeln, P, A, N, "+Y", bmin, bmax)
    assert platz.tolist() == [1, 2, -1, 0, -1]           # spätere Regel gewinnt; Fläche 2 zeigt zur Seite
    assert [b["flaechen"] for b in bericht] == [2, 1, 1, 0] and bericht[0]["platz"] == 1


def test_bereichsregeln_material_und_farbe():
    P = np.zeros((3, 3))
    regeln = fb.bereichsregeln_vorbereiten([{"platz": "Team", "art": "material", "namen": ["Streifen"]},
                                            {"platz": "LightWarm", "art": "farbe", "farbe": "#ffd9a0", "toleranz": 10}],
                                           ["Concrete", "Team", "LightWarm"], [0, 0, 0], [1, 1, 1])
    lab = np.array([fb.hex_zu_lab("#808080"), fb.hex_zu_lab("#808080"), fb.hex_zu_lab("#ffd9a0")])
    platz, _ = fb.bereichsregeln_anwenden(regeln, P, np.ones(3), np.zeros((3, 3)), "+Y", [0, 0, 0], [1, 1, 1],
                                         {"material": ["Wand", "Streifen", "Wand"], "farbe_lab": lab})
    assert platz.tolist() == [-1, 1, 2]


@BLENDER
def test_blender_bereichsregeln_und_richtung(tmp_path):
    """Zwei gleichfarbige Würfel: Regel macht den rechten zu Team, eine zweite nur die Deckfläche des linken zu Steel."""
    ein = _glb_boxen(tmp_path / "ein.glb", [((0, 0, 0), (1, 1, 1), GRAU), ((2, 0, 0), (3, 1, 1), GRAU)])
    aus = tmp_path / "aus.glb"
    regeln = [{"name": "rechts", "platz": "Team", "art": "box", "min": [1.5, -1, -1], "max": [3.5, 2, 2]},
              {"name": "deckel", "platz": "Steel", "art": "box", "min": [-1, 0.5, -1], "max": [1.2, 2, 2], "richtung": [0, 1, 0], "winkel": 10}]
    erg = blender.ausfuehren("materialien.py", ein, aus, _konfig(tmp_path, ["Concrete", "Steel", "Team"], {"bereichsregeln": regeln}))
    flaechen = _material_je_flaeche(aus)
    assert all(m == "Team" for m, p in flaechen if p[0] > 1.5)
    assert {m for m, p in flaechen if p[0] < 1.5 and p[1] > 0.99} == {"Steel"}          # Deckfläche (y = 1)
    assert {m for m, p in flaechen if p[0] < 1.5 and p[1] < 0.99} == {"Concrete"}
    assert [(r["name"], r["platz"], r["flaechen"]) for r in erg["bereichsregeln"]] == [("rechts", "Team", 12), ("deckel", "Steel", 2)]
    zu = {z["platz"]: z for z in erg["zuordnung"]}
    assert zu["Team"]["gefunden"] and zu["Team"]["bereichsregel"] == 1.0
    assert not any("Team" in w for w in erg["warnungen"])
    # unbekannter Platz in einer Regel: klarer Fehler
    with pytest.raises(Exception, match="Gold"):
        blender.ausfuehren("materialien.py", ein, tmp_path / "x.glb",
                           _konfig(tmp_path, ["Concrete"], {"bereichsregeln": [{"platz": "Gold", "art": "box", "min": [0, 0, 0], "max": [1, 1, 1]}]}))


@BLENDER
def test_blender_farben_aus_anderer_datei_und_namen_ohne_suffix(tmp_path):
    """Geometrie aus A (einfarbig), Farben aus B; erneuter Lauf auf einer Datei mit Materialien behält die Namen."""
    geo = _glb_boxen(tmp_path / "geo.glb", [((0, 0, 0), (1, 1, 1), "#808080"), ((2, 0, 0), (3, 1, 1), "#808080")])
    farben = _glb_boxen(tmp_path / "farben.glb", [((0, 0, 0), (1, 1, 1), FARBEN["Beton"]), ((2, 0, 0), (3, 1, 1), FARBEN["Warnung"])])
    aus = tmp_path / "aus.glb"
    blender.ausfuehren("materialien.py", geo, aus, _konfig(tmp_path, ["Concrete", "Hazard"], {"farben_aus": str(farben)}))
    flaechen = _material_je_flaeche(aus)
    assert {m for m, p in flaechen if p[0] < 1.5} == {"Concrete"} and {m for m, p in flaechen if p[0] > 1.5} == {"Hazard"}
    # Eingabe hat schon Materialien „Concrete“/„Hazard“ (ohne Vertexfarben): Farben wieder aus B, Namen ohne .001
    aus2 = tmp_path / "aus2.glb"
    blender.ausfuehren("materialien.py", aus, aus2, _konfig(tmp_path, ["Concrete", "Hazard"], {"farben_aus": str(farben)}))
    namen = {m.get("name") for m in glb_info._json_chunk(aus2)["materials"]}
    assert namen == {"Concrete", "Hazard"}
    assert {m for m, p in _material_je_flaeche(aus2) if p[0] > 1.5} == {"Hazard"}


@BLENDER
def test_materialien_anwenden_geometrie_der_version_und_hinweis(werkstatt_tmp):
    """Version mit Materialien und geänderter Geometrie: Netz aus der Version, Farben aus der Quelle, Hinweis im Manifest."""
    p = projekte.anlegen("Spiel", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, "Anlage")
    n, vd = projekte.neue_version(p, b, m)
    _glb_quader(vd / "modell.glb", [FARBEN["Beton"], FARBEN["Warnung"]])
    versionen.manifest_schreiben(vd, {"modell": m, "version": n, "quelle": "ki", "status": "abnahme"})
    r = mat.materialien_anwenden(p, b, m, n, ["Concrete", "Hazard"])
    # Version „mit besseren Normalen“: etwas verschoben, damit man die Geometriequelle erkennt
    n3, vd3 = projekte.neue_version(p, b, m)
    _glb_boxen(vd3 / "modell.glb", [((0.25, 0, 0), (1.25, 1, 1), "#808080"), ((2.25, 0, 0), (3.25, 1, 1), "#808080")])
    man = versionen.manifest_lesen(projekte.version_pfad(p, b, m, r["version"]))
    versionen.manifest_schreiben(vd3, {**man, "version": n3})
    r4 = mat.materialien_anwenden(p, b, m, n3, ["Concrete", "Hazard"], geometrie_der_version=True, hinweis="Zonen neu")
    v4 = projekte.version_pfad(p, b, m, r4["version"])
    j = glb_info._json_chunk(v4 / "modell.glb")
    xmin = min(j["accessors"][pr["attributes"]["POSITION"]]["min"][0] for pr in j["meshes"][0]["primitives"])
    assert abs(xmin - 0.25) < 1e-4                                       # Geometrie aus v3
    assert {mm for mm, pp in _material_je_flaeche(v4 / "modell.glb") if pp[0] > 2} == {"Hazard"}   # Farben aus v1
    man4 = versionen.manifest_lesen(v4)
    assert man4["materialzuordnung"]["quelle_version"] == n and "Zonen neu" in man4["hinweise"]
    assert d.json_lesen(v4 / "materialzuordnung.json")["geometrie_version"] == n3
