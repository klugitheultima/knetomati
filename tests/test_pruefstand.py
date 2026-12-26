"""🧪 Prüfstand: Schadenszustände lesen und prüfen, Gelenke aus extras (yaw_/pitch_min_deg) und aus Clips, Wünsche mit
Zustand, Pose und Bild – und in der Oberfläche: Zustände umschalten, Wunsch hier, Wiederherstellen, Durchdringung live.
Neutrale Demo-GLBs aus tests/demo_glb.py."""
from __future__ import annotations

import json

import pytest

from tests import demo_glb


# ---------------------------------------------------------------------------------------------------------------- Kern
def test_schaden_lesen_demo(tmp_path):
    from core.dienste import pruefstand
    d = pruefstand.schaden_lesen(demo_glb.pruefstand(tmp_path / "modell.glb"))
    assert [z["name"] for z in d["zustaende"]] == ["intakt", "beschaedigt", "platt", "zerbrochen"]
    assert d["objekte"] == [{"name": "Kiste", "zustaende": ["intakt", "beschaedigt", "platt", "zerbrochen"]}]
    assert d["beilage"] and d["quelle"] in ("eigen", "werkzeug", "eigen+werkzeug")   # mit SC1s schaden.py: +werkzeug
    z = {e["name"]: e for e in d["zustaende"]}
    # Dreiecke wie in zustaende.json: nur die Zustandsknoten; dazu das ganze sichtbare Modell (Sockel, Rohr, Klappe je 12)
    assert z["intakt"]["dreiecke"]["lod0"] == 12 and z["zerbrochen"]["dreiecke"]["lod0"] == 36
    assert z["intakt"]["dreiecke_modell"]["lod0"] == 48 and z["zerbrochen"]["dreiecke_modell"]["lod0"] == 72
    assert not any("zustaende.json nennt" in p["text"] for e in d["zustaende"] for p in e["pruefung"])
    # Höhe und Grundfläche: nur das Objekt mit Zuständen
    assert z["intakt"]["hoehe_max"] == pytest.approx(1.0) and z["beschaedigt"]["hoehe_max"] == pytest.approx(0.85)
    assert z["platt"]["hoehe_max"] == pytest.approx(0.2) and z["intakt"]["unterkante"] == pytest.approx(0.0)
    texte = " | ".join(p["text"] for p in z["platt"]["pruefung"])
    assert "Grundfläche größer als intakt" in texte                      # Hinweis, kein Fehler
    assert z["platt"]["ok"] is True
    br = z["zerbrochen"]["bruchstuecke"]
    assert [b["name"] for b in br] == ["Bruch_01", "Bruch_02", "Bruch_03"]
    assert sum(b["masse_anteil"] for b in br) == pytest.approx(1.0)
    assert any(p["ok"] is True and "durchdringen sich nicht" in p["text"] for p in z["zerbrochen"]["pruefung"])
    assert z["zerbrochen"]["kollision"][0]["drehung_y"] == pytest.approx(0.3)
    assert pruefstand.kollision_welt({"mitte": [1, 2, 3], "groesse": [1, -1, 1]}) == \
        {"mitte": [1.0, 2.0, 3.0], "groesse": [1.0, 1.0, 1.0], "drehung_y": 0.0}
    assert pruefstand.kollision_welt({"mitte": [1, 2]}) is None


def test_schaden_pruefungen_melden_fehler(tmp_path):
    from core.dienste import glb_geometrie as gg, pruefstand, zustaende
    g = demo_glb.pruefstand(tmp_path / "modell.glb", beilage=False)
    j, b = gg._chunks(g)
    j["nodes"][1].pop("extensions")                        # „beschädigt“ ist nicht ausgeblendet
    j["nodes"][2]["translation"] = [-2, 0.3, 0]            # „platt“ schwebt 30 cm
    j["nodes"][6]["extras"]["masse_anteil"] = 0.5          # Masseanteile zusammen 1,3
    j["nodes"][5]["translation"] = [0.4, 0.1, 0.25]        # Bruch_02 steckt in Bruch_01
    zustaende._glb_schreiben(g, j, b)
    z = {e["name"]: e for e in pruefstand.schaden_lesen(g)["zustaende"]}
    assert not z["beschaedigt"]["ok"] and any("nicht über KHR_node_visibility" in p["text"] for p in z["beschaedigt"]["pruefung"])
    assert not z["platt"]["ok"] and any("schwebt 30,0 cm" in p["text"] for p in z["platt"]["pruefung"])
    texte = [p["text"] for p in z["zerbrochen"]["pruefung"] if p["ok"] is False]
    assert any("1,30" in t for t in texte) and any("Bruch_01 ↔ Bruch_02" in t for t in texte)
    assert any("fehlt in beilagen/zustaende.json" in p["text"] for p in z["platt"]["pruefung"])


def test_schaden_werkzeug_wird_eingebunden(tmp_path, monkeypatch):
    """Gibt es das Schaden-Werkzeug (core.dienste.schaden), kommen seine Gesamtprüfung und – ohne Beilage – sein
    Kollisionsvorschlag dazu; ein Fehler darin kostet nur diese Ergänzung."""
    import sys
    import types
    from core.dienste import pruefstand
    g = demo_glb.pruefstand(tmp_path / "modell.glb", beilage=False)
    w = types.ModuleType("core.dienste.schaden")
    w.lesen = lambda glb: {"basis": {"name": "Kiste"}}
    w.lod_dateien = lambda vd: {"lod0": g}
    w.version_pruefen = lambda vd: {"ok": None, "punkte": [{"punkt": "Zustände: Ursprung", "ok": True, "text": "gleich"}]}
    w.pruefen = lambda lods, daten, budget: w.version_pruefen(None)
    w.messen = lambda lods: {"zustaende": [{"name": "platt", "kollision": [{"mitte": [0, 0.1, 0], "groesse": [1, 0.2, 1]}]}]}
    monkeypatch.setitem(sys.modules, "core.dienste.schaden", w)
    d = pruefstand.schaden_lesen(g)
    assert d["quelle"] == "eigen+werkzeug" and d["pruefung_gesamt"] == [{"ok": True, "text": "Zustände: Ursprung: gleich"}]
    platt = next(z for z in d["zustaende"] if z["name"] == "platt")
    assert platt["kollision_vorschlag"] and platt["kollision"][0]["groesse"] == [1, 0.2, 1]
    w.version_pruefen = lambda vd: 1 / 0
    d = pruefstand.schaden_lesen(g)
    assert d["quelle"] == "eigen" and "ZeroDivisionError" in d["werkzeug_fehler"] and len(d["zustaende"]) == 4


def test_modell_ohne_zustaende(tmp_path):
    from core.dienste import pruefstand
    d = pruefstand.schaden_lesen(demo_glb.fahrzeug(tmp_path / "f.glb"))
    assert d["zustaende"] == [] and d["objekte"] == []


def test_gelenke_aus_extras_und_clips(tmp_path):
    from core.dienste import gelenke
    g = demo_glb.pruefstand(tmp_path / "modell.glb")
    gl = {x["name"]: x for x in gelenke.lesen(g)["gelenke"]}
    assert set(gl) == {"Sockel", "Pitch", "Klappe"}
    s, p, k = gl["Sockel"], gl["Pitch"], gl["Klappe"]
    assert s["achse_text"] == "Y" and s["grenzen"] == [-120.0, 120.0] and s["grenzen_quelle"] == "extras"
    assert p["achse_text"] == "X" and p["grenzen"] == [-10.0, 45.0] and p["eltern_gelenk"] == "Sockel"
    assert p["punkt"] == pytest.approx([1.5, 0.7, 0.0])
    # Klappe: nur im Clip „Oeffnen“ bewegt (−80° um X) → Gelenk mit Achse und Bereich aus dem Clip
    assert k["quelle"] == "clip" and k["grenzen_quelle"] == "clip" and k["clips"] == ["Oeffnen"]
    assert abs(k["achse"][0]) == pytest.approx(1.0) and k["grenzen"][0] == 0.0 and k["grenzen"][1] == pytest.approx(80.0)
    assert gelenke.lesen(g, aus_clips=False)["gelenke"][-1]["name"] != "Klappe"
    # Durchdringung: das Rohr schneidet beim Senken den Sockel
    r = gelenke.gelenk_pruefen(g, "Pitch", schritt=5)
    assert not r["frei"] and -10.0 in r["beruehrt_bei"]
    # Grenzen aus dem Clip halten die Klappe im erlaubten Bereich
    assert gelenke.gelenk_pruefen(g, "Klappe", schritt=10)["von"] == 0.0
    from app.ui.bewegung import bereich_text
    assert bereich_text(k).endswith("(aus den Clips abgeleitet)") and bereich_text(s).endswith("(aus extras)")


def test_markierung_mit_zustand_pose_und_bild(tmp_path):
    from core.dienste import pruefstand, versionen
    from app.ui import entscheidung
    pose = pruefstand.pose_aus_stand({"Sockel": 45.0, "Pitch": 0.0}, None)
    assert pose == {"art": "gelenke", "gelenke": {"Sockel": 45.0}, "quelle": "pruefstand", "name": "Prüfstand: Sockel +45,0°"}
    clip = pruefstand.pose_aus_stand({"Sockel": 45.0}, {"name": "Oeffnen", "zeit": 0.5})
    assert clip["art"] == "clip" and clip["zeit"] == 0.5 and "gelenke" not in clip
    assert pruefstand.pose_aus_stand({}, None) is None
    w = versionen.markierung_hinzu(tmp_path, "Delle tiefer", [0, 1, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]},
                                   pose=pose, zustand="platt", bild="markierungen/wunsch_1.png")
    assert w["zustand"] == "platt" and w["pose"]["quelle"] == "pruefstand" and w["bild"] == "markierungen/wunsch_1.png"
    a = versionen.markierung_hinzu(tmp_path, "Klappe hakt", None, None, pose=clip)
    assert a["allgemein"] and "zustand" not in a and a["pose"]["clip"] == "Oeffnen"
    assert "zustand" not in versionen.markierung_hinzu(tmp_path, "intakt", None, zustand="intakt")
    # Nachbessern: der Text sagt, in welchem Zustand und welcher Stellung der Wunsch entstand
    t = entscheidung.wunsch_text(tmp_path, "")
    assert "1) (im Prüfstand: Zustand platt · Sockel +45,0°) Delle tiefer" in t
    assert "2) (allgemein, ohne Stelle) (im Prüfstand: Clip Oeffnen bei 0,50 s) Klappe hakt" in t
    alt = [{"nr": 1, "text": "x", "punkt": [0, 0, 0], "pose": {"name": "Ausgefahren", "clip": "aus", "stelle": "ende"}}]
    assert entscheidung.wunsch_text(None, "", alt) == "1) (im Zustand Ausgefahren) x"


# ---------------------------------------------------------------------------------------------------------- Oberfläche
def test_zustaende_ueber_extras_und_knotennamen(tmp_path):
    """Bestände ohne KHR_node_visibility: Wrack (damage_only, ersetzt replaces), Bauphasen, Gerüst, Betriebszustand –
    je Zustand ein Sichtbarkeitsplan und das Budget je sichtbarem Zustand (nicht alles zusammengezählt)."""
    from core.dienste import glb_geometrie as gg, pruefstand, zustaende
    g = demo_glb.extras_zustaende(tmp_path / "modell.glb")
    d = pruefstand.schaden_lesen(g)
    z = {e["name"]: e for e in d["zustaende"]}
    assert list(z) == ["intakt", "besetzt", "phase_unten", "phase_oben", "zerstoert"]
    assert d["extras_zustaende"] == list(z) and d["objekte"] == []
    assert {k: e["dreiecke"]["lod0"] for k, e in z.items()} == \
        {"intakt": 36, "besetzt": 48, "phase_unten": 24, "phase_oben": 48, "zerstoert": 36}
    assert z["intakt"]["plan"]["verbergen"] == ["Phase_Oben/Fahne", "Geruest", "Zerstoert"]
    assert z["zerstoert"]["plan"]["zeigen"] == ["Phase_Unten", "Phase_Oben", "Zerstoert"]       # Sockel bleibt stehen
    assert set(z["zerstoert"]["plan"]["verbergen"]) == {"Phase_Oben/Wand", "Phase_Oben/Dach", "Phase_Oben/Fahne", "Geruest"}
    assert z["phase_unten"]["text"] == "Bau: Sockel" and "Geruest" in z["phase_unten"]["plan"]["zeigen"]
    assert z["intakt"]["hoehe_max"] == pytest.approx(3.5) and z["zerstoert"]["hoehe_max"] == pytest.approx(1.5)
    assert all(e["ok"] for e in z.values())
    assert not any("zustaende.json" in p["text"] for e in z.values() for p in e["pruefung"])
    assert pruefstand.text("phase_oben") == "Bauphase oben" and pruefstand.text("zerstoert") == "zerstört"
    # replaces nennt einen Knoten, den es nicht gibt → Fehler
    j, b = gg._chunks(g)
    j["nodes"][7]["extras"]["replaces"] = "Phase_Oben/Wand,Phase_Oben/Turm"
    zustaende._glb_schreiben(g, j, b)
    z = {e["name"]: e for e in pruefstand.schaden_lesen(g)["zustaende"]}
    assert not z["zerstoert"]["ok"] and any("Phase_Oben/Turm" in p["text"] for p in z["zerstoert"]["pruefung"])
    # Knotennamen ohne extras: „Destroyed“ ersetzt alles daneben, „Damage“ kommt zum intakten Modell dazu
    j, b = gg._chunks(demo_glb.extras_zustaende(tmp_path / "b.glb"))
    j["nodes"] = [{"name": "Pumpe", "mesh": 1}, {"name": "Damage", "mesh": 2}, {"name": "Destroyed", "mesh": 5},
                  {"name": "Punkt", "translation": [0, 0, 1]}]
    j["scenes"] = [{"nodes": [0, 1, 2, 3]}]
    zustaende._glb_schreiben(tmp_path / "b.glb", j, b)
    z = {e["name"]: e for e in pruefstand.schaden_lesen(tmp_path / "b.glb")["zustaende"]}
    assert list(z) == ["intakt", "beschaedigt", "zerstoert"]
    assert z["intakt"]["plan"] == {"zeigen": ["Pumpe"], "verbergen": ["Damage", "Destroyed"]}
    assert z["beschaedigt"]["dreiecke"]["lod0"] == 24 and z["zerstoert"]["plan"]["zeigen"] == ["Destroyed"]


def test_eigene_zustandsnamen_mit_grundzustand(tmp_path):
    """Unser Format mit eigenen Zustandsnamen (z. B. aus, aktiv, beschaedigt, zerstoert; Standard „aus“): kein
    zusätzliches „intakt“, der sichtbare Basisknoten ist der Grundzustand und steht vorn."""
    from core.dienste import glb_geometrie as gg, pruefstand, zustaende
    g = demo_glb.pruefstand(tmp_path / "modell.glb", beilage=False)
    j, b = gg._chunks(g)
    j["nodes"][0]["extras"]["zustand"] = "aus"
    j["nodes"][1].update({"name": "Kiste_aktiv", "extras": {"zustand": "aktiv"}})
    j["nodes"][3].update({"name": "Kiste_zerstoert", "extras": {"zustand": "zerstoert"}})
    zustaende._glb_schreiben(g, j, b)
    d = pruefstand.schaden_lesen(g)
    z = {e["name"]: e for e in d["zustaende"]}
    assert list(z)[0] == "aus" and set(z) == {"aus", "aktiv", "platt", "zerstoert"}
    assert z["aus"]["dreiecke"]["lod0"] == 12 and z["zerstoert"]["dreiecke"]["lod0"] == 36
    assert z["aus"]["ok"] and not any("ausgeblendet" in p["text"] for p in z["aus"]["pruefung"])
    assert any("Grundfläche größer als aus" in p["text"] for p in z["platt"]["pruefung"])


def test_zustaende_plaene_vom_werkzeug(tmp_path, monkeypatch):
    """Kennt das Schaden-Werkzeug Zustände über extras (chips mit zeigen/verbergen), gehen seine Pläne vor; Zustände,
    die nur das Werkzeug kennt, kommen dazu. Unser eigenes Format bleibt beim Viewer."""
    import types
    from core.dienste import pruefstand
    from core.dienste import zustaende
    g = demo_glb.extras_zustaende(tmp_path / "modell.glb")
    w = types.SimpleNamespace()
    w.chips = lambda glb: [
        {"zustand": "zerstoert", "name": "Zerstört", "zeigen": ["Zerstoert"], "verbergen": ["Phase_Unten", "Phase_Oben"]},
        {"zustand": "ruine", "name": "Ruine", "zeigen": ["Geruest"], "verbergen": ["Phase_Oben"]}]
    monkeypatch.setattr(zustaende, "schaden_zustaende", lambda glb: w.chips(glb))   # SC1-Schnittstelle
    d = pruefstand.schaden_lesen(g)
    z = {e["name"]: e for e in d["zustaende"]}
    assert d["plaene_werkzeug"] and z["zerstoert"]["plan_quelle"] == "werkzeug"
    assert z["zerstoert"]["plan"]["verbergen"] == ["Phase_Unten", "Phase_Oben"]
    assert z["ruine"]["text"] == "Ruine" and z["ruine"]["dreiecke"]["lod0"] == 24       # Sockel + Gerüst
    assert "plan_quelle" not in z["intakt"]
    # Kiste in unserem Format: Werkzeug-Chips ändern nichts am Umschalten
    w.chips = lambda glb: [{"zustand": "platt", "zeigen": ["Kiste_platt"], "verbergen": ["Kiste"]}]
    d = pruefstand.schaden_lesen(demo_glb.pruefstand(tmp_path / "k.glb", beilage=False))
    assert "plan" not in next(e for e in d["zustaende"] if e["name"] == "platt")


@pytest.fixture
def _regelsatz():
    """Regelsatz für Zustandskennzeichen wie in projekt.toml (SC1, tests/test_kennzeichen.py); danach wieder aus."""
    from core.dienste import kennzeichen
    from tests.test_kennzeichen import REGELN
    kennzeichen.regeln_setzen(REGELN)
    yield REGELN
    kennzeichen.regeln_setzen(None)


def test_kennzeichen_des_projekts_gehen_vor(tmp_path, _regelsatz):
    """Hat das Projekt einen Regelsatz, kommen Pläne, Namen und Zahlen aus SC1s Schnittstellen
    (zustaende.kennzeichen_zustaende / ruhe_verbergen) – die eigene Erkennung ist nur der Rückfall."""
    from core.dienste import kennzeichen, pruefstand, zustaende
    g = demo_glb.extras_zustaende(tmp_path / "modell.glb")
    d = pruefstand.schaden_lesen(g)
    z = {e["name"]: e for e in d["zustaende"]}
    assert list(z) == ["intakt", "besetzt", "phase_unten", "phase_oben", "zerstoert"]
    assert all(e.get("plan_herkunft") == "kennzeichen" for e in z.values())
    assert z["intakt"]["plan"]["verbergen"] == zustaende.ruhe_verbergen(g)
    sc1 = {c["id"]: c for c in zustaende.kennzeichen_zustaende(g)}
    for name, kid in (("besetzt", "kennzeichen:betrieb:besetzt"), ("zerstoert", "kennzeichen:schaden:zerstoert"),
                      ("phase_unten", "kennzeichen:phase:unten"), ("phase_oben", "kennzeichen:phase:oben")):
        assert z[name]["dreiecke"]["lod0"] == sc1[kid]["dreiecke"], name
        assert z[name]["text"] == sc1[kid]["name"]
    assert "Geruest" in z["phase_unten"]["plan"]["zeigen"]          # SC1: alles ein, nur „verbergen“ aus
    # eigener Regelsatz mit einem Zustand, den die eigene Erkennung nicht kennt
    kennzeichen.regeln_setzen(_regelsatz + [{"id": "fahne", "knoten": "anschluss_a", "art": "schaden", "zustand": "markiert"}])
    d = pruefstand.schaden_lesen(g)
    assert "markiert" in [e["name"] for e in d["zustaende"]]
    # ohne Regelsatz: Rückfall auf die eigene Erkennung (gleiche Zustände, eigene Pläne)
    kennzeichen.regeln_setzen([])
    d = pruefstand.schaden_lesen(g)
    assert [e["name"] for e in d["zustaende"]] == ["intakt", "besetzt", "phase_unten", "phase_oben", "zerstoert"]
    assert not any(e.get("plan_herkunft") for e in d["zustaende"])


def _fenster(tmp_path, glb_fabrik, name="Kiste"):
    from tests.test_gui import FakeWarteschlange
    from app.hauptfenster import Hauptfenster
    from core.dienste import projekte
    p = projekte.anlegen("Demo", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Teile")
    m = projekte.modell_anlegen(p, b, name)
    n, vd = projekte.neue_version(p, b, m)
    glb_fabrik(vd / "modell.glb")
    f = Hauptfenster(warteschlange_fabrik=FakeWarteschlange, autostart=False)
    f.resize(1700, 1000)
    f.show()
    k = f.kontext
    f.aktualisiere_projektliste()
    k.setze_projekt(p)
    k.aktualisieren()
    k.waehle(b, m, n)
    f.zeige("ansicht")
    return f, vd


def _js(a3, code):
    from tests.test_gui import warte
    r = []
    a3.js_wert(code, r.append)
    warte(lambda: r, 5)
    return json.loads(r[0]) if r and isinstance(r[0], str) else (r[0] if r else None)


def test_pruefstand_zustaende_wunsch_und_wiederherstellen(tmp_path):
    from tests.test_gui import warte
    from core.dienste import versionen
    f, vd = _fenster(tmp_path, demo_glb.pruefstand)
    try:
        s = f.seiten["ansicht"]
        a3, ps, bw = s.ansicht, s.pruefstand, s.bewegung
        assert warte(lambda: a3.hat_webgl() is not None, 15)
        if not a3.hat_webgl():
            pytest.skip("WebGL nicht verfügbar")
        geladen = []
        a3.geladen.connect(geladen.append)
        s.neu()
        assert warte(lambda: geladen, 15) and geladen[-1] == 48
        assert s.b_pruefstand.text() == "🧪 Prüfstand"
        s.pruefstand_starten()
        assert s.schublade.ist_offen("pruefstand") and ps.aktiv and bw.aktiv and s.spalte.isHidden()
        assert list(ps._chips) == ["intakt", "beschaedigt", "platt", "zerbrochen"]
        assert set(bw.karten) == {"Sockel", "Pitch", "Klappe"}
        assert warte(lambda: (_js(a3, "JSON.stringify(viewer.schadenInfo())") or {}).get("objekte") == 1, 5)
        # Zustand umschalten: Knoten werden umgeblendet, Dreiecke im Viewer passen zur Prüfung
        ps.zustand_waehlen("platt")
        info = _js(a3, "JSON.stringify(viewer.schadenInfo())")
        assert info["sichtbar"] == ["Kiste_platt"] and info["dreiecke"] == ps.eintrag("platt")["dreiecke_modell"]["lod0"]
        assert "Grundfläche größer" in " ".join(p["text"] for p in ps.eintrag()["pruefung"])
        assert "Höhe 0,20 m" in ps.kennzahl.text()
        ps.s_boxen.setChecked(True)
        assert warte(lambda: _js(a3, "JSON.stringify(viewer.schadenInfo())")["boxen"] == 1, 3)
        ps.zustand_waehlen("zerbrochen")
        ps.s_bruch.setChecked(True)
        info = _js(a3, "JSON.stringify(viewer.schadenInfo())")
        assert info["sichtbar"] == ["Kiste_zerbrochen"] and info["bruchFarbig"] and info["dreiecke"] == 72
        # Gelenk stellen, Zustand „platt“, dann „Wunsch hier“: Klick aufs Modell (hier direkt) und Text speichern
        ps.zustand_waehlen("platt")
        bw.setze("Sockel", 45.0)
        ps.b_hier.click()
        assert s.b_markieren.isChecked()
        s._markiert([-1.5, 0.2, 0.5], {"pos": [3, 2, 4], "ziel": [0, 0.5, 0]})
        assert ps.neu_box.isVisibleTo(ps) and s.schublade.ist_offen("pruefstand")
        warte(sek=0.6)
        assert "Zustand platt" in ps.stand_text.text() and "Sockel +45" in ps.stand_text.text()
        gespeichert = []
        s.wunsch_gespeichert.connect(gespeichert.append)
        ps.neu_text.setText("Delle tiefer machen")
        ps.b_speichern.click()
        assert warte(lambda: gespeichert, 8)
        w = gespeichert[0]
        assert w["zustand"] == "platt" and w["pose"]["gelenke"] == {"Sockel": 45.0} and w["pose"]["quelle"] == "pruefstand"
        assert w["punkt"] == [-1.5, 0.2, 0.5] and w["kamera"]["pos"] == [3, 2, 4]
        assert w.get("bild") and (vd / w["bild"]).is_file() and (vd / w["bild"]).stat().st_size > 1000
        assert not s.b_markieren.isChecked() and not ps.b_hier.isChecked()
        assert versionen.markierungen_lesen(vd)[0]["zustand"] == "platt"
        assert ps.wunsch_liste.count() == 1 and ps.wunsch_leer.isHidden()
        # Clip an einer Stelle, dann allgemeiner Wunsch (ohne Stelle)
        bw.clip_wahl.setCurrentIndex(bw.clip_wahl.findData("Oeffnen"))
        bw._clip_play(neu=True)
        a3.clip_zeit(0.5)
        assert warte(lambda: bw.clip_jetzt.get("name") == "Oeffnen" and abs(bw.clip_jetzt["zeit"] - 0.5) < 1e-3, 5)
        ps.zustand_waehlen("intakt")
        ps.b_allgemein.click()
        ps.neu_text.setText("Klappe öffnet zu weit")
        gespeichert.clear()
        ps.b_speichern.click()
        assert warte(lambda: gespeichert, 8)
        w2 = gespeichert[0]
        assert w2["allgemein"] and "zustand" not in w2 and w2["pose"]["art"] == "clip" and w2["pose"]["zeit"] == pytest.approx(0.5)
        # Wiederherstellen: anderer Stand, dann Klick auf Wunsch 1 → platt, Sockel 45°, Kamera
        bw._clip_stopp()
        bw.grundstellung()
        ps.zustand_waehlen("zerbrochen")
        s._springe(versionen.markierungen_lesen(vd)[0])
        assert ps.zustand == "platt" and bw.karten["Sockel"].wert_jetzt() == pytest.approx(45.0)
        assert warte(lambda: _js(a3, "JSON.stringify(viewer.schadenInfo())")["sichtbar"] == ["Kiste_platt"], 3)
        assert _js(a3, "JSON.stringify(viewer.bewegungInfo())")["werte"]["Sockel"] == pytest.approx(45.0)
        kam = _js(a3, "JSON.stringify(viewer.kameraInfo())")
        assert kam["pos"] == pytest.approx([3, 2, 4], abs=1e-3)
        # … und Wunsch 2: intakt, Clip „Oeffnen“ angehalten bei 0,5 s
        s._springe(versionen.markierungen_lesen(vd)[1])
        assert ps.zustand == "intakt"
        assert warte(lambda: abs((_js(a3, "JSON.stringify(viewer.clipInfo())") or {}).get("zeit", -1) - 0.5) < 1e-3, 3)
        assert not _js(a3, "JSON.stringify(viewer.clipInfo())")["laeuft"]
        # Schließen: Prüfstand aus, im Viewer wieder intakt; Klick auf den Wunsch öffnet den Prüfstand wieder
        s.schublade.schliessen()
        assert not ps.aktiv and not s.spalte.isHidden() and not s.b_pruefstand.isChecked()
        assert warte(lambda: _js(a3, "JSON.stringify(viewer.schadenInfo())")["sichtbar"] == ["Kiste"], 3)
        s._springe(versionen.markierungen_lesen(vd)[0])
        assert s.schublade.ist_offen("pruefstand") and ps.zustand == "platt"
        assert warte(lambda: _js(a3, "JSON.stringify(viewer.schadenInfo())")["sichtbar"] == ["Kiste_platt"], 3)
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)


def test_pruefstand_durchdringung_live_im_clip(tmp_path):
    from tests.test_gui import warte
    f, _vd = _fenster(tmp_path, demo_glb.fahrzeug, "Fahrzeug")
    try:
        s = f.seiten["ansicht"]
        a3, ps, bw = s.ansicht, s.pruefstand, s.bewegung
        assert warte(lambda: a3.hat_webgl() is not None, 15)
        if not a3.hat_webgl():
            pytest.skip("WebGL nicht verfügbar")
        geladen = []
        a3.geladen.connect(geladen.append)
        s.neu()
        assert warte(lambda: geladen, 15)
        s.pruefstand_starten()
        assert not ps._chips and "keine Schadenszustände" in ps.schaden_leer.text()
        bw.clip_wahl.setCurrentIndex(bw.clip_wahl.findData("Senken"))
        bw._clip_play(neu=True)
        assert warte(lambda: bw._live.get("Senken"), 30)
        a3.clip_zeit(1.0)                                     # Ende: Rohr ganz gesenkt, schneidet die Wanne
        assert warte(lambda: "Wanne" in (_js(a3, "JSON.stringify(viewer.bewegungInfo())") or {}).get("rot", []), 5)
        assert "schneidet" in bw.live_text.text() and "Wanne" in bw.live_text.text()
        a3.clip_zeit(0.0)                                     # Anfang: frei, rot verschwindet
        assert warte(lambda: not (_js(a3, "JSON.stringify(viewer.bewegungInfo())") or {}).get("rot"), 5)
        assert "frei" in bw.live_text.text()
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)


def test_pruefstand_zustaende_ueber_extras_im_viewer(tmp_path):
    """Im Viewer liegen Wrack und intaktes Modell nicht mehr übereinander; der Prüfstand schaltet Wrack, Bauphasen und
    Betriebszustand um; ein Wunsch merkt sich den Zustand."""
    from tests.test_gui import warte
    from core.dienste import versionen
    f, vd = _fenster(tmp_path, demo_glb.extras_zustaende, "Haus")
    try:
        s = f.seiten["ansicht"]
        a3, ps = s.ansicht, s.pruefstand
        assert warte(lambda: a3.hat_webgl() is not None, 15)
        if not a3.hat_webgl():
            pytest.skip("WebGL nicht verfügbar")
        geladen = []
        a3.geladen.connect(geladen.append)
        s.neu()
        assert warte(lambda: geladen, 15) and geladen[-1] == 36          # ohne Prüfstand: nur das intakte Modell
        assert _js(a3, "JSON.stringify(viewer.schadenInfo())")["sonder"] == 5
        s.pruefstand_starten()
        assert list(ps._chips) == ["intakt", "besetzt", "phase_unten", "phase_oben", "zerstoert"]
        assert "Zustände über extras" in ps.schaden_leer.text()
        for name in ("zerstoert", "phase_unten", "besetzt", "phase_oben", "intakt"):
            ps.zustand_waehlen(name)
            assert warte(lambda: _js(a3, "JSON.stringify(viewer.schadenInfo())")["dreiecke"]
                         == ps.eintrag(name)["dreiecke"]["lod0"], 3), name
        ps.zustand_waehlen("zerstoert")
        assert "Zerstoert" in _js(a3, "JSON.stringify(viewer.schadenInfo())")["sichtbar"]
        ps.b_allgemein.click()
        ps.neu_text.setText("Wrack flacher")
        gespeichert = []
        s.wunsch_gespeichert.connect(gespeichert.append)
        ps.b_speichern.click()
        assert warte(lambda: gespeichert, 8) and gespeichert[0]["zustand"] == "zerstoert"
        ps.zustand_waehlen("intakt")
        s._springe(versionen.markierungen_lesen(vd)[0])
        assert ps.zustand == "zerstoert"
        assert warte(lambda: _js(a3, "JSON.stringify(viewer.schadenInfo())")["dreiecke"] == 36, 3)
        s.schublade.schliessen()
        assert warte(lambda: _js(a3, "JSON.stringify(viewer.schadenInfo())")["dreiecke"] == 36, 3)
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)


def test_viewer_ruhe_nach_regelsatz_des_projekts(tmp_path, _regelsatz):
    """In Ruhe blendet der Viewer genau zustaende.ruhe_verbergen aus: Ein Regelsatz ohne Gerüst-Regel lässt das Gerüst
    stehen (die eigene Erkennung hätte es ausgeblendet); der Prüfstand schaltet nach den Plänen des Regelsatzes."""
    from tests.test_gui import warte
    from core.dienste import kennzeichen
    kennzeichen.regeln_setzen([r for r in _regelsatz if r["id"] != "geruest"])
    f, vd = _fenster(tmp_path, demo_glb.extras_zustaende, "Haus")
    try:
        s = f.seiten["ansicht"]
        a3, ps = s.ansicht, s.pruefstand
        assert warte(lambda: a3.hat_webgl() is not None, 15)
        if not a3.hat_webgl():
            pytest.skip("WebGL nicht verfügbar")
        geladen = []
        a3.geladen.connect(geladen.append)
        s.neu()
        assert warte(lambda: geladen, 15)
        assert warte(lambda: _js(a3, "JSON.stringify(viewer.schadenInfo())")["dreiecke"] == 48, 5)   # mit Gerüst
        assert _js(a3, "JSON.stringify(viewer.schadenInfo())")["sonder"] == 2                       # Fahne, Wrack
        s.pruefstand_starten()
        for name in ("zerstoert", "besetzt", "intakt"):
            ps.zustand_waehlen(name)
            assert ps.eintrag(name).get("plan_herkunft") == "kennzeichen"
            assert warte(lambda: _js(a3, "JSON.stringify(viewer.schadenInfo())")["dreiecke"]
                         == ps.eintrag(name)["dreiecke"]["lod0"], 3), name
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)


def test_ego_kamera_laufen_wunsch_und_wiederherstellen(tmp_path):
    """👁 Ego: Start vor dem Modell (−Z) in 1,7 m Augenhöhe mit Blick darauf, WASD mit 1,5 m/s (Umschalt schneller),
    Boden unter den Füßen, Umsehen, „Wunsch hier“ merkt die Augenposition, Esc zurück, Wiederherstellen."""
    from tests.test_gui import warte
    from app.ui import entscheidung
    from core.dienste import versionen
    f, vd = _fenster(tmp_path, demo_glb.extras_zustaende, "Haus")
    try:
        s = f.seiten["ansicht"]
        a3, ps = s.ansicht, s.pruefstand
        assert warte(lambda: a3.hat_webgl() is not None, 15)
        if not a3.hat_webgl():
            pytest.skip("WebGL nicht verfügbar")
        geladen = []
        a3.geladen.connect(geladen.append)
        s.neu()
        assert warte(lambda: geladen, 15)
        orbit = _js(a3, "JSON.stringify(viewer.kameraInfo())")
        assert s.b_ego.text() == "👣 Begehen (Ego)"            # UI13: eigenes Symbol (vorher 👁 wie „Ansicht ▾“)
        _js(a3, "viewer.egoStartArt('vorne'); 1")               # KW1: hier wird der Start vor dem Modell geprüft
        s.b_ego.click()
        assert s.ego_aktiv() and s.b_ego.isChecked() and "WASD" in s.info.text()
        e = _js(a3, "JSON.stringify(viewer.egoInfo())")
        assert e["aktiv"] and e["pos"] == pytest.approx([2.0, 1.7, -3.2], abs=1e-3) and e["yaw"] == pytest.approx(0)
        assert e["ziel"][2] > e["pos"][2]                                     # Blick nach +Z, aufs Modell
        assert _js(a3, "JSON.stringify(viewer.kameraInfo())")["ego"] is True
        # 1 s vorwärts: 1,5 m
        e = _js(a3, "viewer.egoTaste('KeyW', true); const a = viewer.egoSchritt(1); viewer.egoTaste('KeyW', false); "
                    "JSON.stringify(a)")
        assert e["pos"][2] == pytest.approx(-1.7, abs=1e-3) and e["pos"][1] == pytest.approx(1.7, abs=1e-3)
        # Wunsch hier in der Ego-Ansicht: echter Klick in die Bildmitte (auf die Wand)
        s.pruefstand_starten()
        assert ps.b_ego.isChecked()
        ps.zustand_waehlen("besetzt")
        ps.b_hier.click()
        _js(a3, "const el = document.querySelector('canvas'), r = el.getBoundingClientRect(); "
                "const o = {clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, button: 0, bubbles: true}; "
                "el.dispatchEvent(new PointerEvent('pointerdown', o)); el.dispatchEvent(new PointerEvent('pointerup', o)); 1")
        assert warte(lambda: ps.neu_box.isVisibleTo(ps), 5)
        punkt, kam = s._neu_punkt
        assert kam.get("ego") is True and punkt[2] == pytest.approx(0.0, abs=1e-3)       # Wand bei z = 0
        warte(sek=0.6)
        assert "Ego-Kamera" in ps.stand_text.text()
        gespeichert = []
        s.wunsch_gespeichert.connect(gespeichert.append)
        ps.neu_text.setText("Tür breiter")
        ps.b_speichern.click()
        assert warte(lambda: gespeichert, 8)
        w = versionen.markierungen_lesen(vd)[0]
        assert w["kamera"]["ego"] is True and w["zustand"] == "besetzt"
        assert w["kamera"]["pos"] == pytest.approx(e["pos"], abs=1e-3)
        assert "in der Ego-Ansicht, Auge bei x 2,0 / y 1,7 / z -1,7 m" in entscheidung.wunsch_text(vd)
        # mit Umschalt 3× so schnell aufs Haus zu: Kollision (EG1) – die Wand hält in 0,3 m Abstand (Zylinder-Radius)
        e = _js(a3, "viewer.egoTaste('ArrowUp', true); viewer.egoTaste('ShiftLeft', true); const b = viewer.egoSchritt(0.8); "
                    "viewer.egoTaste('ArrowUp', false); viewer.egoTaste('ShiftLeft', false); JSON.stringify(b)")
        assert e["kollision"] and e["pos"][2] == pytest.approx(-0.3, abs=1e-3) and e["fuss"] == pytest.approx(0, abs=1e-3)
        # freies Fliegen (wie Taste C) hinein, dann Kollision wieder an: man steht auf dem Sockel (0,3 m)
        e = _js(a3, "viewer.egoKollision(false); viewer.egoTaste('ArrowUp', true); viewer.egoTaste('ShiftLeft', true); "
                    "const b2 = viewer.egoSchritt(0.8); viewer.egoTaste('ArrowUp', false); viewer.egoTaste('ShiftLeft', false); "
                    "viewer.egoKollision(true); JSON.stringify(viewer.egoSchritt(0.05))")
        assert e["pos"][2] == pytest.approx(3.3, abs=1e-3) and e["fuss"] == pytest.approx(0.3, abs=1e-3)
        assert e["pos"][1] == pytest.approx(2.0, abs=1e-3)
        e = _js(a3, "viewer.egoTaste('KeyD', true); const c = viewer.egoSchritt(1); viewer.egoTaste('KeyD', false); "
                    "JSON.stringify(c)")
        assert e["pos"][0] == pytest.approx(0.5, abs=1e-3)
        e = _js(a3, "JSON.stringify(viewer.egoUmsehen(-200, 0))")
        assert e["yaw"] > 45                                                  # nach links (zu +X) gedreht
        # Esc in der Ansicht: zurück zur Orbit-Kamera (wie vorher), Knöpfe gehen aus
        _js(a3, "window.dispatchEvent(new KeyboardEvent('keydown', {code: 'Escape', key: 'Escape'})); 1")
        assert warte(lambda: not s.ego_aktiv(), 3) and not s.b_ego.isChecked() and not ps.b_ego.isChecked()
        k = _js(a3, "JSON.stringify(viewer.kameraInfo())")
        assert "ego" not in k and k["pos"] == pytest.approx(orbit["pos"], abs=1e-3) and "WASD" not in s.info.text()
        # Wunsch anklicken: Ego-Kamera wieder an derselben Augenposition, Zustand „besetzt“
        ps.zustand_waehlen("intakt")
        s._springe(w)
        assert s.ego_aktiv() and ps.b_ego.isChecked() and ps.zustand == "besetzt"
        assert warte(lambda: (_js(a3, "JSON.stringify(viewer.egoInfo())") or {}).get("aktiv"), 3)
        e2 = _js(a3, "JSON.stringify(viewer.egoInfo())")
        assert e2["pos"] == pytest.approx(w["kamera"]["pos"], abs=1e-3) and e2["yaw"] == pytest.approx(0, abs=0.5)
        # Ansichtswürfel/Einpassen beendet die Ego-Kamera ebenfalls
        a3.ansicht_setzen("vorne")
        assert warte(lambda: not s.ego_aktiv(), 3)
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)


def test_grundriss_overlay_im_pruefstand(tmp_path):
    """Schalter „Grundriss zeigen“ nur mit beilagen/grundriss.json; die Linienzüge liegen über dem Modell, Fehler der
    Grundriss-Prüfung (Kiste in der Tür) sind rot; ohne Prüfstand bzw. ausgeschaltet keine Linien."""
    from tests.test_gui import warte
    from tests.test_grundriss import haus, plan
    from core.dienste import grundriss

    def fabrik(p):
        haus(p, kiste_in_tuer=True)
        grundriss.schreiben(p.parent, plan())
        return p
    assert grundriss.overlay_der_version(tmp_path) is None                   # ohne Beilage: kein Overlay
    f, vd = _fenster(tmp_path, fabrik, "Haus")
    try:
        s = f.seiten["ansicht"]
        a3, ps = s.ansicht, s.pruefstand
        assert warte(lambda: a3.hat_webgl() is not None, 15)
        if not a3.hat_webgl():
            pytest.skip("WebGL nicht verfügbar")
        geladen = []
        a3.geladen.connect(geladen.append)
        s.neu()
        assert warte(lambda: geladen, 15)
        s.pruefstand_starten()
        assert ps.grundriss_zeile.isVisibleTo(ps) and not ps.s_grundriss.isChecked()
        ps.s_grundriss.setChecked(True)
        info = lambda: _js(a3, "JSON.stringify(viewer.grundrissInfo())")      # noqa: E731
        assert warte(lambda: info()["linien"] == 7, 8)                       # 4 Wände, Tür, Fenster, Raum
        i = info()
        assert i["arten"] == {"wand": 4, "oeffnung": 2, "raum": 1} and i["rot"] >= 1
        assert "rot" in ps.grundriss_info.text()
        rot = [x for x in grundriss.overlay_der_version(vd)["linien"] if x["ok"] is False]
        assert any(x["art"] == "oeffnung" and x["name"] == "tuer" for x in rot)
        assert all(x["farbe"] == grundriss.FARBEN["fehler"] for x in rot)
        ps.s_grundriss.setChecked(False)
        assert warte(lambda: info()["linien"] == 0, 3)
        ps.s_grundriss.setChecked(True)
        assert warte(lambda: info()["linien"] == 7, 3)
        s.schublade.schliessen()                                              # Prüfstand zu: Linien weg
        assert warte(lambda: info()["linien"] == 0, 3) and not ps.s_grundriss.isChecked()
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)


def test_grundriss_schalter_nur_mit_beilage(tmp_path):
    from tests.test_gui import warte
    f, vd = _fenster(tmp_path, demo_glb.pruefstand)
    try:
        s = f.seiten["ansicht"]
        s.pruefstand_starten()
        assert not s.pruefstand.grundriss_zeile.isVisibleTo(s.pruefstand)
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)
