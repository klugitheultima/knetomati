"""Schnelle Tests der Motoren – ohne GPU, ohne ComfyUI. Blender wird an einem kleinen GLB geprüft."""
import json
import struct
import sys
import time
from pathlib import Path

import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG))
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

from core.motoren import blender, comfyui, diktat, gpu, warteschlange  # noqa: E402
import _gemeinsam as gem  # noqa: E402

HAT_BLENDER = bool(blender.blender_bin())


def mache_glb(pfad: Path, groesse=(1.0, 2.0, 3.0), versatz=(5.0, 5.0, 5.0)) -> Path:
    """Quader (12 Dreiecke) als GLB, Y oben; Ausdehnung (x, y, z) in Dateiachsen."""
    sx, sy, sz = (g / 2 for g in groesse)
    ecken = [(x, y, z) for x in (-sx, sx) for y in (-sy, sy) for z in (-sz, sz)]
    ecken = [(x + versatz[0], y + versatz[1], z + versatz[2]) for x, y, z in ecken]
    idx = [0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 4, 5, 0, 5, 1, 2, 3, 7, 2, 7, 6, 0, 2, 6, 0, 6, 4, 1, 5, 7, 1, 7, 3]
    pos = b"".join(struct.pack("<3f", *e) for e in ecken)
    ind = b"".join(struct.pack("<H", i) for i in idx) + b"\x00\x00"
    lo = [min(e[i] for e in ecken) for i in range(3)]
    hi = [max(e[i] for e in ecken) for i in range(3)]
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
         "buffers": [{"byteLength": len(pos) + len(ind)}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
                         {"buffer": 0, "byteOffset": len(pos), "byteLength": len(idx) * 2}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3", "min": lo, "max": hi},
                       {"bufferView": 1, "componentType": 5123, "count": len(idx), "type": "SCALAR"}]}
    jb = json.dumps(j).encode()
    jb += b" " * (-len(jb) % 4)
    bin_ = pos + ind
    bin_ += b"\x00" * (-len(bin_) % 4)
    gesamt = 12 + 8 + len(jb) + 8 + len(bin_)
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, gesamt) + struct.pack("<II", len(jb), 0x4E4F534A) + jb
                     + struct.pack("<II", len(bin_), 0x004E4942) + bin_)
    return pfad


# ---------- Graph ----------
def test_graph_remesh_und_aufloesung():
    g512 = comfyui.baue_graph("bild.png", 512, 42, 300000, "x")
    g1536 = comfyui.baue_graph("bild.png", 1536, 42, 300000, "x")
    assert "up" not in g512 and g1536["up"]["inputs"]["target_resolution"] == 1536
    for g in (g512, g1536):
        assert g["dec"]["inputs"]["mesh"] == ["remesh", 0]           # Remesh vor Decimate ist Pflicht
        assert g["remesh"]["inputs"]["sign_mode.fill"] == 20.0
        assert g["save"]["class_type"] == "SaveGLB" and g["img"]["inputs"]["image"] == "bild.png"
    assert g512["dshape"]["inputs"]["samples"] == ["k2", 0] and g1536["dshape"]["inputs"]["samples"] == ["k3", 0]


def test_graph_verweise_vollstaendig():
    for aufl in (512, 1536):
        g = comfyui.baue_graph("b.png", aufl, 7, 1000, "p")
        for nid, n in g.items():
            for v in n["inputs"].values():
                if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                    assert v[0] in g, f"{nid} verweist auf fehlenden Knoten {v[0]}"


def test_graph_freistellen():
    g = comfyui.baue_graph_freistellen("b.png", "p")
    assert g["save"]["inputs"]["images"] == ["join", 0]


# ---------- Maß-Logik ----------
AUSD = (0.2, 1.0, 0.5)   # Blender: X=breite, Y=tiefe, Z=hoehe


def test_masslogik_genau_und_einheiten():
    f = gem.faktor_bereich([{"was": "hoehe", "wert": 50, "einheit": "cm", "art": "genau"}], AUSD)
    assert f["faktor"] == pytest.approx(1.0)
    f = gem.faktor_bereich([{"was": "laenge", "wert": 0.9, "einheit": "m", "art": "genau"}], AUSD)
    assert f["faktor"] == pytest.approx(0.9)          # laenge = max(X, Y)


def test_masslogik_grenzen():
    assert gem.faktor_bereich([{"was": "hoehe", "wert": 0.25, "art": "hoechstens", "einheit": "m"}], AUSD)["faktor"] == pytest.approx(0.5)
    assert gem.faktor_bereich([{"was": "hoehe", "wert": 2, "art": "hoechstens", "einheit": "m"}], AUSD)["faktor"] == 1.0
    assert gem.faktor_bereich([{"was": "breite", "wert": 0.4, "art": "mindestens", "einheit": "m"}], AUSD)["faktor"] == pytest.approx(2.0)
    f = gem.faktor_bereich([{"was": "hoehe", "wert": 1.0, "wert2": 2.0, "art": "bereich", "einheit": "m"}], AUSD)
    assert f["faktor"] == pytest.approx(2.0)
    assert gem.faktor_bereich([], AUSD)["faktor"] == 1.0


def test_masslogik_konflikt_und_grundriss():
    f = gem.faktor_bereich([{"was": "hoehe", "wert": 1, "art": "hoechstens", "einheit": "m"},
                            {"was": "breite", "wert": 1, "art": "mindestens", "einheit": "m"}], AUSD)
    assert f["konflikt"]
    f = gem.faktor_bereich([{"was": "grundriss", "wert": 2, "wert2": 0.4, "art": "genau", "einheit": "m"}], AUSD)
    assert f["faktor"] == pytest.approx(2.0) and not f["konflikt"]


# ---------- Blender-Skripte ----------
@pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")
def test_blender_messen_anpassen_reduzieren_vorschau(tmp_path):
    glb = mache_glb(tmp_path / "q.glb", (1.0, 2.0, 3.0))
    m = blender.messen(glb)
    assert m["dreiecke"] == 12 and m["masse_m"] == pytest.approx([1.0, 2.0, 3.0], abs=1e-4)

    a = blender.anpassen(glb, tmp_path / "a.glb", [{"was": "hoehe", "wert": 0.5, "art": "genau", "einheit": "m"}])
    assert a["alle_ok"] and a["faktor"] == pytest.approx(0.25)
    m2 = blender.messen(tmp_path / "a.glb")
    assert m2["masse_m"] == pytest.approx([0.25, 0.5, 0.75], abs=1e-4)
    # Ursprung unten mittig (Y oben)
    assert m2["bbox_min"][1] == pytest.approx(0.0, abs=1e-4)
    assert (m2["bbox_min"][0] + m2["bbox_max"][0]) / 2 == pytest.approx(0.0, abs=1e-4)
    assert (m2["bbox_min"][2] + m2["bbox_max"][2]) / 2 == pytest.approx(0.0, abs=1e-4)

    # Z oben: Höhe wird die Z-Achse der Datei
    blender.anpassen(glb, tmp_path / "z.glb", [{"was": "hoehe", "wert": 1.0, "art": "genau", "einheit": "m"}], oben="+Z")
    mz = blender.messen(tmp_path / "z.glb", "+Z")
    assert mz["bbox_min"][2] == pytest.approx(0.0, abs=1e-4) and mz["masse_m"][2] == pytest.approx(1.0, abs=1e-4)

    rz = blender.reduzieren(tmp_path / "z.glb", tmp_path / "rz.glb", 100, oben="+Z")
    assert rz["masse_m"] == pytest.approx(mz["masse_m"], abs=1e-3)   # Z-oben bleibt durch die Kette erhalten
    r = blender.reduzieren(glb, tmp_path / "r.glb", 100)
    assert r["dreiecke"] <= 100 and (tmp_path / "r.glb").is_file()

    bilder = blender.vorschau(glb, tmp_path / "v", (30, 150))
    assert len(bilder) == 2 and all(p.is_file() and p.stat().st_size > 1000 for p in bilder)


@pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")
def test_blender_fehler_wird_gemeldet(tmp_path):
    with pytest.raises(blender.BlenderFehler):
        blender.messen(tmp_path / "gibtsnicht.glb")


# ---------- GPU / Diktat ----------
def test_gpu_status_form():
    s = gpu.status()
    assert s == {"verfuegbar": False} or {"belegt_mb", "gesamt_mb", "prozesse", "frei"} <= set(s)


def test_diktat_verfuegbar_gibt_tupel():
    ok, grund = diktat.Diktat().verfuegbar()
    assert isinstance(ok, bool) and isinstance(grund, str)


# ---------- Warteschlange mit echten Diensten (W1), falscher ComfyUI ----------
class FalscherComfy:
    @property
    def pid(self):
        return 4242 if self.laeuft() else None

    def __init__(self, tmp):
        self.tmp = tmp
        self.gestartet = 0
        self.gestoppt = 0

    def laeuft(self):
        return self.gestartet > self.gestoppt

    def starten(self):
        self.gestartet += 1

    def stoppen(self):
        self.gestoppt = self.gestartet

    def freigeben(self):
        pass

    def bild_zu_3d(self, bild, ziel, aufloesung=1536, seed=42, dreiecke=300000, fortschritt=None, abbrechen=None):
        mache_glb(Path(ziel), (0.2, 1.0, 0.8))
        if fortschritt:
            fortschritt("KI rechnet …", 0.5)
        return {"dauer_s": 1.0, "vram_spitze_mb": 123, "datei": str(ziel)}


def warte_auf(ws, job_id, ziele=("fertig", "fehler", "abgebrochen"), sek=120):
    ende = time.time() + sek
    while time.time() < ende:
        j = next(x for x in ws.liste() if x["id"] == job_id)
        if j["status"] in ziele:
            return j
        time.sleep(0.2)
    raise AssertionError("Zeitüberschreitung")


@pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")
def test_warteschlange_kneten_ende_zu_ende(tmp_path, monkeypatch):
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(tmp_path))
    from core.dienste import auftraege, projekte
    p = projekte.anlegen("Testwelt", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Waffen")
    m = projekte.modell_anlegen(p, b, "Axt")
    a = auftraege.anlegen(p, {"titel": "Axt", "bereich": b, "modell": m, "weg": "ki",
                              "masse": [{"was": "hoehe", "wert": 0.5, "einheit": "m", "art": "genau"}]})
    bild = tmp_path / "bild.png"
    bild.write_bytes(b"png")
    ereignisse = []
    comfy = FalscherComfy(tmp_path)
    ws = warteschlange.Warteschlange(tmp_path, beobachter=ereignisse.append, comfy=comfy)
    monkeypatch.setattr(warteschlange.gpu, "fremde_prozesse", lambda *a, **k: [])
    try:
        jid = ws.einreihen("kneten", {"projekt": p, "bereich": b, "modell": m, "bild": str(bild), "aufloesung": 512,
                                      "max_dreiecke": 8, "masse": a["masse"], "auftrag": a["id"]})
        j = warte_auf(ws, jid)
        assert j["status"] == "fertig", j
        vdir = projekte.version_pfad(p, b, m, j["ergebnis"]["version"])
        man = json.loads((vdir / "manifest.json").read_text())
        assert man["status"] == "abnahme" and man["dreiecke"] <= 12 and man["quelle"] == "ki"
        assert man["masse_m"][1] == pytest.approx(0.5, abs=1e-3)
        assert (vdir / "modell.glb").is_file() and (vdir / "vorschau" / "ansicht_0.png").is_file()
        assert auftraege.lade(p, a["id"])["status"] == "abnahme"
        assert any(e["job"]["status"] == "fertig" for e in ereignisse)
        assert (tmp_path / "daten" / "jobs" / f"{jid}.json").is_file()
        time.sleep(0.5)
        assert comfy.gestoppt == comfy.gestartet >= 1   # ComfyUI nach der Schlange wieder aus
    finally:
        ws.beenden()


def test_warteschlange_wartet_bei_fremdem_gpu_prozess_und_bricht_ab(tmp_path, monkeypatch):
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(tmp_path))
    monkeypatch.setattr(warteschlange, "GPU_WARTE_S", 0.1)
    monkeypatch.setattr(warteschlange.gpu, "fremde_prozesse", lambda *a, **k: [{"pid": 1, "name": "/usr/bin/spiel", "mb": 5000}])
    monkeypatch.setattr(warteschlange, "_dienste", lambda: type("D", (), {"auftraege": type("A", (), {
        "status_setzen": staticmethod(lambda *a, **k: None)})}))
    bild = tmp_path / "b.png"
    bild.write_bytes(b"x")
    ws = warteschlange.Warteschlange(tmp_path, comfy=FalscherComfy(tmp_path))
    try:
        # _job_kneten braucht Projekt-Dienste vor dem GPU-Test nur für budget/oben -> max_dreiecke/oben angeben
        jid = ws.einreihen("kneten", {"projekt": "p", "bereich": "b", "modell": "m", "bild": str(bild),
                                      "max_dreiecke": 10, "oben": "+Y", "auftrag": "a"})
        j = warte_auf(ws, jid, ("wartet_gpu",), 10)
        assert "GPU belegt" in j["meldung"] and "spiel" in j["meldung"]
        ws.abbrechen(jid)
        assert warte_auf(ws, jid, ("abgebrochen",), 10)["status"] == "abgebrochen"
    finally:
        ws.beenden()


@pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")
def test_kneten_ohne_masse_ohne_budget_bild_aus_quellen(tmp_path, monkeypatch):
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(tmp_path))
    from core.dienste import auftraege, projekte
    p = projekte.anlegen("Schnell", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Kram")
    m = projekte.modell_anlegen(p, b, "Ding")
    q = projekte.modell_pfad(p, b, m) / "quellen"
    q.mkdir(exist_ok=True)
    (q / "ding.png").write_bytes(b"png")
    (q / "quellen.json").write_text(json.dumps([{"datei": "ding.png", "art": "ki_eingabe"}]))
    a = auftraege.anlegen(p, {"titel": "Ding", "bereich": b, "modell": m, "weg": "ki"})
    comfy = FalscherComfy(tmp_path)
    ws = warteschlange.Warteschlange(tmp_path, comfy=comfy)
    monkeypatch.setattr(warteschlange.gpu, "fremde_prozesse", lambda *a, **k: [])
    try:
        jid = ws.einreihen("kneten", {"projekt": p, "bereich": b, "modell": m, "masse": [], "max_dreiecke": None,
                                      "anweisung": "mach es rund", "auftrag": a["id"]})
        j = warte_auf(ws, jid)
        assert j["status"] == "fertig", j
        man = json.loads((projekte.version_pfad(p, b, m, 1) / "manifest.json").read_text())
        assert man["anweisung"] == "mach es rund" and man["parameter"]["max_dreiecke"] == warteschlange.STANDARD_DREIECKE
        assert man["parameter"]["skalierfaktor"] == 1.0 and man["masse_m"] == pytest.approx([0.2, 1.0, 0.8], abs=1e-3)
        assert auftraege.lade(p, a["id"])["status"] == "abnahme"
    finally:
        ws.beenden()


@pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")
def test_kneten_bild_aus_modelljson_und_varianten(tmp_path, monkeypatch):
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(tmp_path))
    from core.dienste import projekte
    p = projekte.anlegen("Var", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Kram")
    m = projekte.modell_anlegen(p, b, "Ding")
    q = projekte.modell_pfad(p, b, m) / "quellen"
    q.mkdir(exist_ok=True)
    (q / "a.png").write_bytes(b"png")
    (q / "b.png").write_bytes(b"png")
    (q / "quellen.json").write_text(json.dumps([{"datei": "a.png", "art": "ki_eingabe"}]))
    projekte.modell_speichern(p, b, m, {"eingabe": "b.png", "einstellungen": {"aufloesung": 1024, "max_dreiecke": 100, "varianten": 2}})
    seeds = []

    class C(FalscherComfy):
        def bild_zu_3d(self, bild, ziel, aufloesung=1536, seed=42, **k):
            seeds.append((Path(bild).name, aufloesung, seed))
            return super().bild_zu_3d(bild, ziel)

    ws = warteschlange.Warteschlange(tmp_path, comfy=C(tmp_path))
    monkeypatch.setattr(warteschlange.gpu, "fremde_prozesse", lambda *a, **k: [])
    try:
        j = warte_auf(ws, ws.einreihen("kneten", {"projekt": p, "bereich": b, "modell": m}))
        assert j["status"] == "fertig", j
        assert seeds == [("b.png", 1024, 42), ("b.png", 1024, 43)] and j["ergebnis"]["versionen"] == [1, 2]
    finally:
        ws.beenden()


# ---------- Rückfall bei Speichermangel, Ausrichtung, Normalen, Vorschau ----------
def test_aufloesung_stufen_und_graph():
    assert comfyui.STANDARD_AUFLOESUNG == 1024
    assert comfyui.naechste_stufe(1536) == 1024 and comfyui.naechste_stufe(1024) == 512 and comfyui.naechste_stufe(512) is None
    assert comfyui.ist_speichermangel(RuntimeError("CUDA out of memory. Tried to allocate"))
    # Knoten erlaubt nur 1024–2048: 768 wird zur 512er-Stufe, krumme Werte auf Schritt 128
    assert "up" not in comfyui.baue_graph("b.png", 768, 1, 1000, "x")
    assert comfyui.baue_graph("b.png", 1100, 1, 1000, "x")["up"]["inputs"]["target_resolution"] == 1152


def test_warteschlange_rueckfall_bei_speichermangel(tmp_path, monkeypatch):
    from core.dienste import projekte
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(tmp_path))
    monkeypatch.setattr(warteschlange.gpu, "fremde_prozesse", lambda *a, **k: [])
    p = projekte.anlegen("Rueck", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Kram")
    m = projekte.modell_anlegen(p, b, "Ding")
    bild = tmp_path / "bild.png"
    bild.write_bytes(b"png")
    versuche = []

    class C(FalscherComfy):
        def bild_zu_3d(self, bild, ziel, aufloesung=1024, **k):
            versuche.append(aufloesung)
            if aufloesung > 512:
                raise comfyui.ComfyFehler("ComfyUI-Fehler: CUDA out of memory")
            return super().bild_zu_3d(bild, ziel)

    ws = warteschlange.Warteschlange(tmp_path, comfy=C(tmp_path))
    try:
        j = warte_auf(ws, ws.einreihen("kneten", {"projekt": p, "bereich": b, "modell": m, "bild": str(bild),
                                                   "max_dreiecke": 100}))
        assert j["status"] == "fertig", j
        assert versuche == [1024, 512]            # Standard ist 1024, dann eine Stufe tiefer
        man = json.loads((projekte.version_pfad(p, b, m, j["ergebnis"]["version"]) / "manifest.json").read_text())
        assert man["parameter"]["aufloesung"] == 512 and man["parameter"]["aufloesung_gewuenscht"] == 1024
        assert "gerechnet wurde mit 512" in man["hinweise"][0] and "Grafikspeicher" in man["hinweise"][0] and man["rueckfall"][0]["von"] == 1024
    finally:
        ws.beenden()


def test_stufenwahl_nach_voxelzahl():
    assert comfyui.sonde_stufen(1536) == [1536, 1408, 1280, 1152, 1024] and comfyui.sonde_stufen(512) == []
    mauer = {1536: 34669, 1280: 23652, 1024: 14756}
    assert comfyui.waehle_stufe(1536, mauer)[0] == 1280                     # Mauer: 1536 zu groß, 1280 passt
    assert comfyui.waehle_stufe(1024, mauer) == (1024, "")                   # gewünschte Stufe passt: kein Grund
    kiste = {1536: 126970, 1280: 89465, 1024: 56440}
    st, grund = comfyui.waehle_stufe(1536, kiste)
    assert st == 512 and "zu viele" in grund
    assert comfyui.waehle_stufe(512, kiste)[0] == 512
    tank = {1280: 52000, 1152: 41000, 1024: 33193}                          # Tank lief bei 1024 (9,15 GB)
    assert comfyui.waehle_stufe(1280, tank)[0] == 1024
    # Klartext fürs Manifest und für Timo
    h = comfyui.rueckfall_hinweis(1536, 1024, [{"art": "voxel"}])
    assert "1536" in h and "1024" in h and "Details" in h
    assert "langsam" in comfyui.rueckfall_hinweis(1024, 512, [{"art": "zeit"}])
    assert comfyui.rueckfall_hinweis(1024, 1024, []) == ""
    assert "Grafikkarte" in comfyui.klartext_fehler(comfyui.ComfyFehler("CUDA out of memory 7.98 GiB"))
    assert "Grafikkarte" in comfyui.klartext_fehler(comfyui.ZeitgrenzeFehler("x"))
    assert "Protokoll" in comfyui.klartext_fehler(ValueError("irgendwas"))


def test_sonde_graph_und_voxelzahlen():
    g = comfyui.baue_graph_sonde("b.png", [1536, 1280])
    voll = comfyui.baue_graph("b.png", 1024)
    for k in ("k1", "ss", "k2", "cond"):   # gleiche Knoten wie im Hauptgraphen (ComfyUI nimmt sie aus dem Zwischenspeicher)
        assert g[k] == voll[k]
    assert g["up1536"]["inputs"]["target_resolution"] == 1536 and g["txt1280"]["inputs"]["source"] == ["up1280", 2]
    assert "k3" not in g and "dtex" not in g
    text = "{'samples': tensor([[[[0.]]]]), 'coords': tensor([[0, 1, 2, 3]]), 'coord_counts': tensor([34669]), 'coord_resolution': 96}"
    assert comfyui.voxel_zahlen({"outputs": {"txt1536": {"text": [text]}, "andere": {"text": ["x"]}}}) == {1536: 34669}


def test_hochladen_name_ist_eindeutig(tmp_path, monkeypatch):
    gesehen = []
    c = comfyui.ComfyUI(tmp_path)
    monkeypatch.setattr(c, "_post", lambda pfad, daten, ctype="", timeout=0: (gesehen.append(daten), {"name": "x"})[1])
    a, b = tmp_path / "a" / "referenz.png", tmp_path / "b" / "referenz.png"
    for p, inh in ((a, b"eins"), (b, b"zwei")):
        p.parent.mkdir()
        p.write_bytes(inh)
        c._hochladen(p)
    n1 = gesehen[0].split(b'filename="')[1].split(b'"')[0]
    n2 = gesehen[1].split(b'filename="')[1].split(b'"')[0]
    assert n1 != n2 and n1.startswith(b"referenz_") and n1.endswith(b".png")


def test_zeitgrenze_erkennt_haengenden_schritt(monkeypatch):
    """Der Lauscher meldet seit langem keinen Fortschritt: _ausfuehren bricht ab und meldet ZeitgrenzeFehler."""
    c = comfyui.ComfyUI(Path("/nonexistent"))
    posts = []
    monkeypatch.setattr(comfyui, "SCHRITT_MAX_S", 0.2)
    monkeypatch.setattr(comfyui.gpu, "status", lambda: {})

    class L:
        ok = True
        stopp = False
        knoten, sampler, letzter_schritt = "k3", True, "k3 4/12"
        def __init__(self, *a): self.seit = time.time() - 100
        def start(self): pass

    monkeypatch.setattr(comfyui, "_Lauscher", L)
    monkeypatch.setattr(c, "_post", lambda pfad, daten, *a, **k: (posts.append(pfad), {"prompt_id": "p1"})[1])
    monkeypatch.setattr(c, "_get", lambda pfad, timeout=30: {})
    monkeypatch.setattr(comfyui.time, "sleep", lambda s: time.sleep(0.01) if False else None)
    t0 = comfyui.time.time
    zaehler = iter(range(1000))
    monkeypatch.setattr(comfyui.time, "time", lambda: t0() + next(zaehler) * 3)
    with pytest.raises(comfyui.ZeitgrenzeFehler, match="ausgelagert"):
        c._ausfuehren({"x": {}}, 10)
    assert "/interrupt" in posts


def test_warteschlange_vorpruefung_senkt_stufe_und_zeitgrenze_wiederholt(tmp_path, monkeypatch):
    from core.dienste import projekte
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(tmp_path))
    monkeypatch.setattr(warteschlange.gpu, "fremde_prozesse", lambda *a, **k: [])
    p = projekte.anlegen("Sonde", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Kram")
    m = projekte.modell_anlegen(p, b, "Ding")
    bild = tmp_path / "bild.png"
    bild.write_bytes(b"png")
    versuche = []

    class C(FalscherComfy):
        def sonde(self, bild, stufen, seed=42, abbrechen=None):
            return {1536: 34669, 1280: 23652, 1024: 14756}

        def bild_zu_3d(self, bild, ziel, aufloesung=1024, **k):
            versuche.append(aufloesung)
            if aufloesung == 1280:   # Vorprüfung sagt „passt“, der Lauf hängt trotzdem (ausgelagert)
                raise comfyui.ZeitgrenzeFehler("Zeitgrenze: 90 s ohne Fortschritt")
            return super().bild_zu_3d(bild, ziel)

    comfy = C(tmp_path)
    ws = warteschlange.Warteschlange(tmp_path, comfy=comfy)
    try:
        j = warte_auf(ws, ws.einreihen("kneten", {"projekt": p, "bereich": b, "modell": m, "bild": str(bild),
                                                   "aufloesung": 1536, "max_dreiecke": 100}))
        assert j["status"] == "fertig", j
        assert versuche == [1280, 1024]       # 1536 vorab übersprungen, 1280 zu langsam, dann 1024
        man = json.loads((projekte.version_pfad(p, b, m, j["ergebnis"]["version"]) / "manifest.json").read_text())
        assert man["parameter"]["aufloesung"] == 1024 and man["parameter"]["aufloesung_gewuenscht"] == 1536
        assert [r["art"] for r in man["rueckfall"]] == ["voxel", "zeit"]
        assert "langsam" in man["hinweise"][0] and "1536" in man["hinweise"][0]
    finally:
        ws.beenden()


def test_warteschlange_fehlertext_ist_klartext(tmp_path, monkeypatch):
    from core.dienste import projekte
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(tmp_path))
    monkeypatch.setattr(warteschlange.gpu, "fremde_prozesse", lambda *a, **k: [])
    p = projekte.anlegen("Fehler", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Kram")
    m = projekte.modell_anlegen(p, b, "Ding")
    bild = tmp_path / "bild.png"
    bild.write_bytes(b"png")

    class C(FalscherComfy):
        def bild_zu_3d(self, *a, **k):
            raise comfyui.ComfyFehler("ComfyUI-Fehler: Allocation on device 0 would exceed allowed memory. (out of memory)")

    ws = warteschlange.Warteschlange(tmp_path, comfy=C(tmp_path))
    try:
        j = warte_auf(ws, ws.einreihen("kneten", {"projekt": p, "bereich": b, "modell": m, "bild": str(bild),
                                                   "aufloesung": 512, "max_dreiecke": 100}))
        assert j["status"] == "fehler"
        assert "Grafikkarte" in j["meldung"] and "Allocation" not in j["meldung"]
        assert "Allocation" in j["technik"]
        assert "Allocation" in (tmp_path / "logs" / "knetomati.log").read_text(encoding="utf-8")
    finally:
        ws.beenden()


# ---------- Maße: Achsen einzeln, höchstens 10 % ----------
MAUER = [{"was": "hoehe", "wert": 5.3, "einheit": "m", "art": "genau"},
         {"was": "grundriss", "wert": 8, "wert2": 2.1, "einheit": "m", "art": "genau"}]


def test_achsenfaktoren_mauer_innerhalb_zwei_prozent():
    ist = (8.17, 2.40, 5.30)                                  # Blender: X lang, Y Tiefe, Z oben (gleichmäßig war so)
    af = gem.achsen_faktoren(MAUER, ist)
    assert af["einzeln"] and not af["verzerrt"] and not af["hinweise"]
    fx, fy, fz = af["faktoren"]
    assert 8.17 * fx == pytest.approx(8.0, rel=0.02) and 2.40 * fy == pytest.approx(2.1, rel=0.02) and 5.3 * fz == pytest.approx(5.3, rel=0.02)
    s = af["gleichmaessig"]
    assert all(abs(f / s - 1) <= 0.1 + 1e-9 for f in af["faktoren"])


def test_achsenfaktoren_deckel_zehn_prozent_mit_hinweis():
    af = gem.achsen_faktoren([{"was": "hoehe", "wert": 5.3, "einheit": "m", "art": "genau"},
                              {"was": "tiefe", "wert": 1.0, "einheit": "m", "art": "genau"}], (8.0, 2.4, 5.3))
    assert af["verzerrt"] and any("Tiefe" in h for h in af["hinweise"]) and all("10 %" in h for h in af["hinweise"])
    s = af["gleichmaessig"]
    assert all(abs(f / s - 1) <= 0.1 + 1e-9 for f in af["faktoren"])


def test_achsenfaktoren_gleichmaessig_wenn_moeglich():
    af = gem.achsen_faktoren([{"was": "hoehe", "wert": 1.0, "einheit": "m", "art": "genau"}], (1.0, 2.0, 0.5))
    assert not af["einzeln"] and af["faktoren"] == (2.0, 2.0, 2.0)
    af = gem.achsen_faktoren([], (1.0, 2.0, 0.5))
    assert af["faktoren"] == (1.0, 1.0, 1.0)


@pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")
def test_blender_mauer_masse_und_verzerrungsgrenze(tmp_path):
    glb = mache_glb(tmp_path / "mauer.glb", (8.17, 5.30, 2.40))   # Dateiachsen X, Y oben, Z: so kam die Mauer aus der KI
    a = blender.anpassen(glb, tmp_path / "a.glb", MAUER)
    assert a["achsen_einzeln"] and not a["verzerrt"] and a["alle_ok"]
    assert blender.messen(tmp_path / "a.glb")["masse_m"] == pytest.approx([8.0, 5.3, 2.1], rel=0.02)
    # unerreichbares Maß: höchstens 10 % Verzerrung, deutlicher Hinweis
    zu_viel = [MAUER[0], {"was": "grundriss", "wert": 8, "wert2": 1.0, "einheit": "m", "art": "genau"}]
    b = blender.anpassen(glb, tmp_path / "b.glb", zu_viel)
    assert b["verzerrt"] and b["hinweise"] and not b["alle_ok"]
    s = b["faktor"]
    fx, fy, fz = b["achsenfaktoren"]
    assert all(abs(f / s - 1) <= 0.1 + 1e-4 for f in (fx, fy, fz))


def test_pruefliste_zeigt_verzerrung(tmp_path, monkeypatch):
    from core.dienste import versionen
    vd = tmp_path / "versionen" / "v1"
    vd.mkdir(parents=True)
    versionen.manifest_schreiben(vd, {"dreiecke": 10, "masse_m": [8.0, 5.3, 2.16], "lizenz": {"art": "eigen"},
        "massanpassung": {"verzerrt": True, "einzeln": True, "hinweise": ["Tiefe (Y): Soll 1 m, erreicht 2.16 m"],
                          "achsenfaktoren": [0.9, 1.0, 0.9]}})
    pl = versionen.pruefliste("x", {"masse": MAUER}, vd)
    zeile = next(z for z in pl if z["punkt"] == "Maße verzerrt")
    assert zeile["ok"] is False and "10 %" in zeile["text"] and "Tiefe" in zeile["text"]
    versionen.manifest_aendern(vd, massanpassung={"verzerrt": False, "einzeln": True, "achsenfaktoren": [0.98, 1, 0.9], "hinweise": []})
    assert any(z["punkt"] == "Achsen einzeln angepasst" and z["ok"] for z in versionen.pruefliste("x", {"masse": MAUER}, vd))


def test_braucht_drehung_logik():
    breit = {"was": "breite", "wert": 2.1, "einheit": "m", "art": "genau"}
    tief = {"was": "tiefe", "wert": 8, "einheit": "m", "art": "genau"}
    assert gem.braucht_drehung([breit, tief], (8.0, 2.0, 2.1))          # Modell längs X, Soll längs Tiefe
    assert not gem.braucht_drehung([breit, tief], (2.0, 8.0, 2.1))
    assert not gem.braucht_drehung([breit], (8.0, 2.0, 2.1))            # nur ein Maß
    assert not gem.braucht_drehung([dict(breit, wert=2.0), dict(tief, wert=2.1)], (8.0, 2.0, 1))  # fast quadratisch
    grund = {"was": "grundriss", "wert": 8, "wert2": 2.1, "einheit": "m", "art": "genau"}   # Mauer 8 x 2,1 m
    assert gem.braucht_drehung([grund], (2.4, 8.17, 5.3))                # KI legte die Länge quer
    assert not gem.braucht_drehung([grund], (8.17, 2.4, 5.3))
    assert not gem.braucht_drehung([dict(grund, wert2=None)], (2.4, 8.17, 5.3))   # ohne zweite Kante keine Richtung


@pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")
def test_blender_ausrichtung_normalen_und_vorschau(tmp_path):
    glb = mache_glb(tmp_path / "mauer.glb", (8.0, 2.0, 2.1))            # Dateiachsen: lang in X, Tiefe (Z) 2,1
    soll = [{"was": "breite", "wert": 2.1, "art": "genau", "einheit": "m"},
            {"was": "tiefe", "wert": 8, "art": "genau", "einheit": "m"}]
    a = blender.anpassen(glb, tmp_path / "a.glb", soll)
    assert a["gedreht_90"] and a["faktor"] == pytest.approx(1.0, rel=0.02)
    assert blender.messen(tmp_path / "a.glb")["masse_m"] == pytest.approx([2.1, 2.0, 8.0], abs=1e-3)
    # passt schon: nicht drehen
    a2 = blender.anpassen(tmp_path / "a.glb", tmp_path / "b.glb", soll)
    assert not a2["gedreht_90"]
    # Normalen: Würfel behält harte Kanten (24 Eckpunkte mit Normalen im GLB)
    r = blender.reduzieren(tmp_path / "a.glb", tmp_path / "r.glb", 100)
    assert r["normalen"] and r["winkel_hart"] == 35.0
    b = (tmp_path / "r.glb").read_bytes()
    j = json.loads(b[20:20 + struct.unpack("<I", b[12:16])[0]])
    assert "NORMAL" in j["meshes"][0]["primitives"][0]["attributes"] and j["accessors"][0]["count"] == 24
    # Vorschau: Ecke oben links dunkel (Hintergrund), nicht hellgrau
    png = blender.vorschau(glb, tmp_path / "v", (30,))[0]
    from PIL import Image
    px = Image.open(png).convert("RGB").getpixel((5, 5))
    assert max(px) < 70


# ---------- MAT3: Materialien in der Kneten-Kette ----------
class FarbigerComfy(FalscherComfy):
    """Liefert ein Modell mit Vertexfarben (fünf Würfel in Beton, Stahl, Warnorange, Teamblau, Licht)."""

    def bild_zu_3d(self, bild, ziel, aufloesung=1536, seed=42, dreiecke=300000, fortschritt=None, abbrechen=None):
        from tests.test_materialien import FARBEN, _glb_quader
        _glb_quader(Path(ziel), list(FARBEN.values()))
        return {"dauer_s": 1.0, "vram_spitze_mb": 1, "datei": str(ziel)}


def _kette_vorbereiten(tmp_path, monkeypatch, plaetze):
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(tmp_path))
    from core.dienste import auftraege, projekte
    p = projekte.anlegen("Testwelt", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, "Anlage")
    a = auftraege.anlegen(p, {"titel": "Anlage", "bereich": b, "modell": m, "weg": "ki", "materialplaetze": plaetze})
    bild = tmp_path / "bild.png"
    bild.write_bytes(b"png")
    monkeypatch.setattr(warteschlange.gpu, "fremde_prozesse", lambda *a, **k: [])
    return p, b, m, a, bild


@pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")
def test_kette_wendet_materialien_direkt_auf_die_version_an(tmp_path, monkeypatch):
    plaetze = ["Concrete", "SteelDark", "Hazard", "Team", "Light"]
    p, b, m, a, bild = _kette_vorbereiten(tmp_path, monkeypatch, plaetze)
    from core.dienste import glb, projekte
    ws = warteschlange.Warteschlange(tmp_path, comfy=FarbigerComfy(tmp_path))
    try:
        j = warte_auf(ws, ws.einreihen("kneten", {"projekt": p, "bereich": b, "modell": m, "bild": str(bild), "aufloesung": 512,
                                                  "max_dreiecke": 1000, "masse": [], "auftrag": a["id"]}))
        assert j["status"] == "fertig", j
        assert projekte.versionen_liste(projekte.modell_pfad(p, b, m)) == [1]       # keine Extra-Version
        vdir = projekte.version_pfad(p, b, m, 1)
        man = json.loads((vdir / "manifest.json").read_text())
        assert sorted(man["materialien"]) == sorted(plaetze) == sorted(glb.info(vdir / "modell.glb")["materialien"])
        mz = man["materialzuordnung"]
        assert mz["plaetze"] == plaetze and mz["quelle_version"] == 1 and mz["quelle_datei"] == "modell_farben.glb"
        assert mz["umfaerbbar"] == {"Team": "team"} and "Team" not in mz["nicht_gefunden"]
        assert mz["anteile"]["Concrete"] > 0 and not mz.get("fehler")
        assert (vdir / "modell_farben.glb").is_file() and (vdir / "materialzuordnung.json").is_file()
        assert man["dateien"]["modell.glb"] == warteschlange._sha256(vdir / "modell.glb")
        assert (vdir / "vorschau" / "ansicht_0.png").is_file()
        from core.dienste import versionen
        x = next(z for z in versionen.pruefliste(p, a["id"], vdir) if z["punkt"] == "Materialplätze")
        assert x["ok"] is True, x
    finally:
        ws.beenden()


@pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")
def test_kette_materialfehler_laesst_kneten_nicht_scheitern(tmp_path, monkeypatch):
    p, b, m, a, bild = _kette_vorbereiten(tmp_path, monkeypatch, ["Concrete", "Team"])
    from core.dienste import materialien, projekte, versionen

    def kaputt(*args, **kw):
        raise RuntimeError("Blender abgestürzt")
    monkeypatch.setattr(materialien, "anwenden_auf_datei", kaputt)
    ws = warteschlange.Warteschlange(tmp_path, comfy=FarbigerComfy(tmp_path))
    try:
        j = warte_auf(ws, ws.einreihen("kneten", {"projekt": p, "bereich": b, "modell": m, "bild": str(bild), "aufloesung": 512,
                                                  "max_dreiecke": 1000, "masse": [], "auftrag": a["id"]}))
        assert j["status"] == "fertig", j
        vdir = projekte.version_pfad(p, b, m, 1)
        man = json.loads((vdir / "manifest.json").read_text())
        assert (vdir / "modell.glb").is_file() and man["status"] == "abnahme"
        assert man["materialzuordnung"]["fehler"] is True and "Materialien nicht angewendet" in man["materialzuordnung"]["warnungen"][0]
        assert any("Materialien nicht angewendet" in h for h in man["hinweise"])
        assert "Materialschritt fehlgeschlagen" in (tmp_path / "logs" / "knetomati.log").read_text(encoding="utf-8")
        assert not (vdir / "modell_farben.glb").exists()
        assert next(z for z in versionen.pruefliste(p, a["id"], vdir) if z["punkt"] == "Materialplätze")["ok"] is False
    finally:
        ws.beenden()


def test_kette_ohne_plaetze_laesst_modell_unberuehrt(tmp_path, monkeypatch):
    if not HAT_BLENDER:
        pytest.skip("Blender fehlt")
    p, b, m, a, bild = _kette_vorbereiten(tmp_path, monkeypatch, [])
    from core.dienste import projekte
    ws = warteschlange.Warteschlange(tmp_path, comfy=FarbigerComfy(tmp_path))
    try:
        j = warte_auf(ws, ws.einreihen("kneten", {"projekt": p, "bereich": b, "modell": m, "bild": str(bild), "aufloesung": 512,
                                                  "max_dreiecke": 1000, "masse": [], "auftrag": a["id"]}))
        assert j["status"] == "fertig", j
        man = json.loads((projekte.version_pfad(p, b, m, 1) / "manifest.json").read_text())
        assert "materialzuordnung" not in man and not (projekte.version_pfad(p, b, m, 1) / "modell_farben.glb").exists()
    finally:
        ws.beenden()


@pytest.mark.skipif(not HAT_BLENDER, reason="Blender fehlt")
def test_job_art_materialien_legt_neue_version_an(tmp_path, monkeypatch):
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(tmp_path))
    from core.dienste import projekte, versionen
    from tests.test_materialien import FARBEN, _glb_quader
    p = projekte.anlegen("Testwelt", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Umgebung")
    m = projekte.modell_anlegen(p, b, "Anlage")
    n, vd = projekte.neue_version(p, b, m)
    _glb_quader(vd / "modell.glb", list(FARBEN.values()))
    versionen.manifest_schreiben(vd, {"modell": m, "version": n, "status": "abnahme", "materialien": []})
    assert "materialien" in warteschlange.ARTEN
    ws = warteschlange.Warteschlange(tmp_path, comfy=FarbigerComfy(tmp_path))
    try:
        j = warte_auf(ws, ws.einreihen("materialien", {"projekt": p, "bereich": b, "modell": m, "version": n,
                                                       "plaetze": ["Concrete", "Hazard", "Team"]}))
        assert j["status"] == "fertig", j
        assert j["ergebnis"]["version"] == 2 and "Hazard" in j["ergebnis"]["anteile"]
        man2 = versionen.manifest_lesen(projekte.version_pfad(p, b, m, 2))
        assert man2["materialzuordnung"]["quelle_version"] == 1 and "Team" in man2["materialien"]
    finally:
        ws.beenden()


def test_abholen_nimmt_gewaehlte_eingabe(tmp_path, monkeypatch):
    """Beim Abholen zählt die in der Werkstatt gewählte Eingabe (modell.json „eingabe“), nicht das alphabetisch erste Bild."""
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(tmp_path))
    from app import schnellstart
    from core.dienste import _datei as d, projekte
    pr = projekte.anlegen("Test", "godot")["id"]
    b = projekte.bereich_anlegen(pr, "Umgebung")
    mid = projekte.modell_anlegen(pr, b, "Tank")
    md = projekte.modell_pfad(pr, b, mid)
    (md / "quellen").mkdir(exist_ok=True)
    for n in ("referenz.png", "referenz_freigestellt.png"):
        (md / "quellen" / n).write_bytes(b"\x89PNG")
    mj = d.json_lesen(md / "modell.json")
    mj["eingabe"] = "referenz_freigestellt.png"
    d.json_schreiben(md / "modell.json", mj)
    assert schnellstart._bild_fuer_auftrag(pr, {"bereich": b, "modell": mid, "id": "x"}).name == "referenz_freigestellt.png"


def test_laenge_mit_tiefe_auf_x():
    """E-Motorrad-Fall: Länge 2,2 + Tiefe 0,8 – die Länge muss auf X, nicht auf dieselbe Achse wie die Tiefe."""
    import importlib.util
    import pathlib
    spec = importlib.util.spec_from_file_location("_gem", pathlib.Path(__file__).parents[1] / "werkzeuge" / "blender" / "_gemeinsam.py")
    gem = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gem)
    masse = [{"was": "laenge", "wert": 2.2, "einheit": "m", "art": "genau"},
             {"was": "tiefe", "wert": 0.8, "einheit": "m", "art": "genau"},
             {"was": "hoehe", "wert": 1.1, "einheit": "m", "art": "genau"}]
    assert gem.braucht_drehung(masse, (0.6, 1.0, 1.0))            # Modell liegt längs Y → drehen
    assert not gem.braucht_drehung(masse, (1.0, 0.6, 1.0))
    z = gem.achsenziele(masse, (0.6, 1.0, 1.0))
    assert z[0] == (2.2, 2.2) and z[1] == (0.8, 0.8) and z[2] == (1.1, 1.1)
