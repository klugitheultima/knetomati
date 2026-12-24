"""Modus „Bewegung“: Gelenke lesen, Durchdringung prüfen (core), MCP-Werkzeuge und die Ansicht in der Oberfläche."""

from __future__ import annotations

import json

import pytest

from tests import demo_glb


# ---------------------------------------------------------------- Kern
def test_gelenke_lesen_fahrzeug(tmp_path):
    from core.dienste import gelenke
    info = gelenke.lesen(demo_glb.fahrzeug(tmp_path / "f.glb"))
    namen = [g["name"] for g in info["gelenke"]]
    assert namen == ["Turm", "Rohr"]                       # Baumreihenfolge: Eltern vor Kindern
    turm, rohr = info["gelenke"]
    assert turm["achse_text"] == "Y" and turm["grenzen"] is None and turm["eltern_gelenk"] is None
    assert rohr["achse_text"] == "X" and rohr["grenzen"] == [-20.0, 20.0]
    assert rohr["eltern_gelenk"] == "Turm" and rohr["eltern_teil"] == "Turm" and rohr["pfad"] == "Turm/Rohr"
    assert rohr["abhaengig"]["von"] == "Turm"
    assert gelenke.untergrenze_bei(rohr, 0) == pytest.approx(-20.05, abs=0.01)
    assert gelenke.untergrenze_bei(rohr, 180) == pytest.approx(-2.86, abs=0.01)
    assert gelenke.untergrenze_bei(rohr, 540) == gelenke.untergrenze_bei(rohr, 180)
    assert [c["name"] for c in info["clips"]] == ["Schwenk", "Senken"] and info["clips"][0]["dauer_s"] == 1.0
    assert info["figur"] is False


def test_gelenke_lesen_figur_und_teile_json(tmp_path):
    from core.dienste import gelenke
    info = gelenke.lesen(demo_glb.figur(tmp_path / "fig.glb"))
    assert info["figur"] and info["knochen"] == 2
    assert [(g["name"], g["art"], g["eltern_gelenk"]) for g in info["gelenke"]] == [("Becken", "knochen", None),
                                                                                   ("Oberkoerper", "knochen", "Becken")]
    # teile.json ergänzt bewegliche Teile, die die GLB nicht kennt
    glb = demo_glb.fahrzeug(tmp_path / "modell.glb")
    (tmp_path / "teile.json").write_text(json.dumps({"teile": [
        {"name": "Klappe", "beweglich": {"art": "scharnier", "achse": [1, 0, 0], "punkt": [0, 1, 3], "grenzen": [0, 90]}},
        {"name": "Turm", "beweglich": {"art": "drehen", "achse": [0, 1, 0], "punkt": [0, 1, 0]}}]}))
    gl = {g["name"]: g for g in gelenke.lesen(glb)["gelenke"]}
    assert gl["Klappe"]["quelle"] == "teile.json" and gl["Klappe"]["fehlt_in_glb"] and gl["Turm"]["quelle"] == "glb"


def test_gelenk_pruefen_findet_durchdringung_und_beachtet_stellung(tmp_path):
    from core.dienste import gelenke
    glb = demo_glb.fahrzeug(tmp_path / "f.glb")
    r = gelenke.gelenk_pruefen(glb, "Rohr", schritt=5)
    assert r["verbunden"] == [{"teil": "Rohr", "mit": "Turm"}]        # Rohrwurzel im Turm zählt nicht
    assert not r["frei"] and -20.0 in r["beruehrt_bei"] and 0.0 not in r["beruehrt_bei"]
    assert r["betroffen"][0]["teil"] == "Wanne" and r["betroffen"][0]["gegen"] == "Rohr"
    assert all("Kollision" not in b["teil"] for b in r["betroffen"])     # Kollisionskörper werden nicht gemessen
    # nur bis −5°: frei
    assert gelenke.gelenk_pruefen(glb, "Rohr", schritt=5, von=-5, bis=20)["frei"]
    # Turm um 90° gedreht: Rohr zeigt zur Seite über die schmale Wanne hinaus – andere Stellen, andere Ergebnisse
    seite = gelenke.gelenk_pruefen(glb, "Rohr", schritt=5, stellung={"Turm": 90})
    assert seite["stellung"] == {"Turm": 90.0} and seite["posen"] != r["posen"]
    turm = gelenke.gelenk_pruefen(glb, "Turm", schritt=30)
    assert turm["frei"] and turm["kleinster_abstand_m"] == pytest.approx(0.02, abs=1e-3)
    assert set(turm["bewegte_teile"]) == {"Turm", "Rohr"}
    with pytest.raises(ValueError):
        gelenke.gelenk_pruefen(glb, "gibtsnicht")


def test_clip_pruefen(tmp_path):
    from core.dienste import gelenke
    glb = demo_glb.fahrzeug(tmp_path / "f.glb")
    s = gelenke.clip_pruefen(glb, "Schwenk", schritte=6)
    assert s["frei"] and len(s["bilder"]) == 7 and s["bewegte_teile"] == ["Rohr", "Turm"]
    z = gelenke.clip_pruefen(glb, "Senken", schritte=10)
    assert not z["frei"] and z["bilder_mit_schnitt"] >= 1 and not z["bilder"][0]["schnitt"]
    assert 0 < z["schlechteste_zeit_s"] <= 1 and z["betroffen"][0]["teil"] == "Wanne"
    with pytest.raises(ValueError):
        gelenke.clip_pruefen(demo_glb.figur(tmp_path / "fig.glb"), "Winken")


def test_mcp_gelenke_und_bewegung(tmp_path):
    import mcp_server
    from core.dienste import projekte
    p = projekte.anlegen("Demo", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Fahrzeuge")
    m = projekte.modell_anlegen(p, b, "Panzer")
    n, vd = projekte.neue_version(p, b, m)
    demo_glb.fahrzeug(vd / "modell.glb")

    def aufruf(name, **a):
        r = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": a}})["result"]
        return r, (json.loads(r["content"][0]["text"]) if not r.get("isError") else r["content"][0]["text"])

    _, info = aufruf("gelenke_lesen", projekt=p, bereich=b, modell=m)
    assert info["version"] == n and [g["name"] for g in info["gelenke"]] == ["Turm", "Rohr"]
    _, erg = aufruf("bewegung_pruefen", projekt=p, bereich=b, modell=m, gelenk="Rohr", schritt=10)
    assert not erg["frei"] and erg["betroffen"][0]["teil"] == "Wanne"
    _, erg = aufruf("bewegung_pruefen", projekt=p, bereich=b, modell=m, clip="Schwenk", bilder=4)
    assert erg["frei"] and erg["clip"] == "Schwenk"
    r, text = aufruf("bewegung_pruefen", projekt=p, bereich=b, modell=m)
    assert r["isError"] and "gelenk oder clip" in text


def test_texte_der_ansicht():
    from app.ui.bewegung import beschreibung, ergebnis_text, wert_text
    g = {"name": "Rohr", "art": "drehen", "achse_text": "X", "eltern_gelenk": "Turm", "grenzen": [-8.6, 20.1]}
    assert beschreibung(g) == "dreht um X · hängt an Turm · −8,6° … +20,1°"
    assert wert_text({"art": "schiene"}, 0.25) == "+250 mm"
    t, ok = ergebnis_text({"art": "drehen", "posen": [{}] * 5, "posen_mit_schnitt": 2, "beruehrt_bei": [-20, -15],
                           "betroffen": [{"teil": "Wanne"}], "luft_m": 0})
    assert ok is False and "Wanne" in t and "−20,0°" in t
    t, ok = ergebnis_text({"art": "drehen", "posen": [{}], "posen_mit_schnitt": 0, "kleinster_abstand_m": 0.01,
                           "schlechteste_pose": 3.0, "luft_m": 0.015, "betroffen": []})
    assert ok is None and "1,0 cm" in t


# ---------------------------------------------------------------- Oberfläche
def test_bewegung_ansicht_in_3d(tmp_path):
    from tests.test_gui import FakeWarteschlange, warte
    from app.hauptfenster import Hauptfenster
    from core.dienste import projekte
    p = projekte.anlegen("Demo", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Fahrzeuge")
    m = projekte.modell_anlegen(p, b, "Panzer")
    n, vd = projekte.neue_version(p, b, m)
    demo_glb.fahrzeug(vd / "modell.glb")
    f = Hauptfenster(warteschlange_fabrik=FakeWarteschlange, autostart=False)
    f.resize(1600, 950)
    f.show()
    try:
        k = f.kontext
        f.aktualisiere_projektliste()
        k.setze_projekt(p)
        k.aktualisieren()
        k.waehle(b, m, n)
        f.zeige("ansicht")
        s = f.seiten["ansicht"]
        a3, bw = s.ansicht, s.bewegung
        assert warte(lambda: a3.hat_webgl() is not None, 15)
        if not a3.hat_webgl():
            pytest.skip("WebGL nicht verfügbar")
        geladen = []
        a3.geladen.connect(geladen.append)
        s.neu()
        assert warte(lambda: geladen, 15)
        s.bewegung_starten()
        assert s.schublade.ist_offen("pruefstand") and s.b_bewegung.isChecked() and s.spalte.isHidden()
        assert list(bw.karten) == ["Turm", "Rohr"] and bw.clip_wahl.count() == 2

        def js(code):
            r = []
            a3.js_wert(code, r.append)
            warte(lambda: r, 5)
            return json.loads(r[0]) if r and isinstance(r[0], str) else (r[0] if r else None)
        assert warte(lambda: (js("JSON.stringify(viewer.bewegungInfo())") or {}).get("gelenke") == 2, 5)
        # Regler stellen → 3D folgt; Turm auf 180° hebt die Untergrenze des Rohrs an (abhängige Grenze)
        bw.setze("Turm", 180.0)
        bw.setze("Rohr", -15.0)
        warte(sek=0.3)
        info = js("JSON.stringify(viewer.bewegungInfo())")
        assert info["werte"]["Turm"] == 180 and info["werte"]["Rohr"] == pytest.approx(-2.9, abs=0.05)
        assert bw.karten["Rohr"].hinweis.isVisible() and "Turm" in bw.karten["Rohr"].hinweis.text()
        # Bereich abfahren: JS meldet die Werte, der Regler läuft mit
        werte = []
        a3.gelenk_wert.connect(lambda nme, w: werte.append((nme, w)))
        a3.abfahren("Turm", 1.2)
        assert warte(lambda: any(nme == "Turm" and w < -100 for nme, w in werte), 5)
        bw.grundstellung()
        # Clip abspielen
        bw.clip_wahl.setCurrentIndex(bw.clip_wahl.findData("Schwenk"))
        bw._clip_play(neu=True)
        assert warte(lambda: (js("JSON.stringify(viewer.clipInfo())") or {}).get("laeuft"), 5)
        assert warte(lambda: bw.zeitleiste.value() > 0, 5)
        bw._clip_stopp()
        # Durchdringung prüfen (Hintergrund) → Ergebnis, rote Teile, Punkte
        bw.waehle("Rohr")
        fertig = []
        assert bw.pruefen("gelenk", fertig.append)
        assert warte(lambda: fertig, 30)
        assert not fertig[0][0]["frei"] and bw.ergebnis_liste.count() == 1
        info = js("JSON.stringify(viewer.bewegungInfo())")
        assert "Wanne" in info["rot"] and info["punkte"] >= 1
        f.grab().save(str(tmp_path / "bewegung.png"))
        # Schließen stellt alles zurück
        s.schublade.schliessen()
        assert not bw.aktiv and not s.spalte.isHidden() and not s.b_bewegung.isChecked()
        assert warte(lambda: (js("JSON.stringify(viewer.bewegungInfo())") or {}).get("an") is False, 5)
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)


def test_geskinnte_figur_wird_gezeigt(tmp_path):
    """Figuren mit Skin (Bindepose, Knochen) erscheinen im Viewer und füllen das Bild (Kamera passt sich an)."""
    from PySide6.QtGui import QImage
    from tests.test_gui import FakeWarteschlange, warte
    from app.hauptfenster import Hauptfenster
    from core.dienste import projekte
    p = projekte.anlegen("Demo", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Figuren")
    m = projekte.modell_anlegen(p, b, "Wache")
    n, vd = projekte.neue_version(p, b, m)
    demo_glb.figur(vd / "modell.glb")
    f = Hauptfenster(warteschlange_fabrik=FakeWarteschlange, autostart=False)
    f.resize(1500, 900)
    f.show()
    try:
        k = f.kontext
        f.aktualisiere_projektliste()
        k.setze_projekt(p)
        k.aktualisieren()
        k.waehle(b, m, n)
        f.zeige("ansicht")
        s = f.seiten["ansicht"]
        a3 = s.ansicht
        assert warte(lambda: a3.hat_webgl() is not None, 15)
        if not a3.hat_webgl():
            pytest.skip("WebGL nicht verfügbar")
        geladen = []
        a3.geladen.connect(geladen.append)
        s.neu()
        assert warte(lambda: geladen, 15) and geladen[-1] == 32
        warte(sek=0.5)
        ziel = tmp_path / "figur.png"
        fertig = []
        a3.bild_speichern(ziel, fertig.append)
        assert warte(lambda: fertig, 5)
        img = QImage(str(ziel))
        w, h = img.width(), img.height()
        # Mitte des Bildes: die Figur (deckend, hell genug) – nicht nur Hintergrund
        treffer = sum(1 for x in range(w // 2 - 20, w // 2 + 20, 4) for y in range(h // 2 - 40, h // 2 + 40, 4)
                      if img.pixelColor(x, y).alpha() > 200 and img.pixelColor(x, y).lightness() > 60)
        assert treffer > 20
        s.bewegung_starten()
        bw = s.bewegung
        assert [g["art"] for g in bw.info["gelenke"]] == ["knochen", "knochen"] and bw.s_skelett.isVisibleTo(bw)
        bw.s_skelett.setChecked(True)
        r = []
        a3.js_wert("JSON.stringify(viewer.bewegungInfo())", r.append)
        assert warte(lambda: r, 5) and json.loads(r[0])["skelett"] is True
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)


def _zwei_klappen(pfad, kreuzen: bool):
    """Zwei Klappen (A, B), beide im Clip bewegt, dazu Kind „A_Kind“, das in Ruhe in A steckt (Gelenkverbindung)."""
    b = demo_glb._Bau()
    meshes = [b.kasten((-0.5, 0, -0.05), (0.5, 1, 0.05)), b.kasten((-0.1, 0.9, -0.08), (0.1, 1.2, 0.08))]
    nodes = [{"name": "A", "mesh": 0, "translation": [-1.5, 0, 0], "children": [2]},
             {"name": "B", "mesh": 0, "translation": [1.5, 0, 0]},
             {"name": "A_Kind", "mesh": 1}]
    t = b.daten("f", [0.0, 1.0], "SCALAR", 5126, True)
    ziel_a = [1.5, 0, 0] if kreuzen else [-1.5, 0, 0.5]
    ta = b.daten("3f", [[-1.5, 0, 0], ziel_a], "VEC3", 5126)
    tb = b.daten("3f", [[1.5, 0, 0], [1.5, 0.1, 0]], "VEC3", 5126)
    anim = [{"name": "Klappen", "samplers": [{"input": t, "output": ta}, {"input": t, "output": tb}],
             "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}},
                          {"sampler": 1, "target": {"node": 1, "path": "translation"}}]}]
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [0, 1]}], "nodes": nodes, "meshes": meshes, "animations": anim})
    return pfad


def test_clip_pruefen_untereinander(tmp_path):
    from core.dienste import gelenke
    glb = _zwei_klappen(tmp_path / "k.glb", kreuzen=True)
    # ohne Option: bewegte Teile werden nicht gegeneinander gemessen, es gibt kein ruhendes Teil -> frei
    alt = gelenke.clip_pruefen(glb, "Klappen", schritte=8)
    assert alt["frei"] and "untereinander" not in alt
    r = gelenke.clip_pruefen(glb, "Klappen", schritte=8, untereinander=True)
    u = r["untereinander"]
    assert not r["frei"] and u["bilder_mit_schnitt"] >= 1 and ["A", "B"] in u["paare"]
    assert ["A_Kind", "B"] in u["paare"]                         # Kind läuft mit A durch B
    assert u["verbunden"] == [{"teil": "A", "mit": "A_Kind"}]     # steckt in Ruhe in A: nicht gewertet
    assert not r["bilder"][0]["untereinander"]["schnitt"] and r["bilder"][-1]["untereinander"]["schnitt"]
    assert u["kleinster_abstand_m"] == 0.0 and 0.5 < u["schlechteste_zeit_s"] <= 1
    frei = gelenke.clip_pruefen(_zwei_klappen(tmp_path / "f.glb", kreuzen=False), "Klappen", schritte=8,
                                untereinander=True)
    assert frei["frei"] and frei["untereinander"]["bilder_mit_schnitt"] == 0 and frei["untereinander"]["paare"] == []


def test_clip_pruefen_untereinander_starr(tmp_path):
    """Zwei Geschwister unter einem bewegten Elternteil stecken in Ruhe ineinander und bewegen sich gleich:
    keine neue Berührung möglich -> „starr“, nicht als Schnitt gezählt. Ein zweites Teil fährt hindurch -> Schnitt."""
    from core.dienste import gelenke
    b = demo_glb._Bau()
    meshes = [b.kasten((-0.5, 0, -0.5), (0.5, 0.2, 0.5)), b.kasten((-0.2, 0.2, -0.2), (0.2, 0.6, 0.2)),
              b.kasten((-0.1, 0.5, -0.1), (0.3, 0.8, 0.1))]
    nodes = [{"name": "Wagen", "mesh": 0, "children": [1, 2]},
             {"name": "Ladung", "mesh": 1}, {"name": "Flecken", "mesh": 2},
             {"name": "Ramme", "mesh": 1, "translation": [3, 0, 0]}]
    t = b.daten("f", [0.0, 1.0], "SCALAR", 5126, True)
    tw = b.daten("3f", [[0, 0, 0], [0, 0.3, 0]], "VEC3", 5126)
    tr = b.daten("3f", [[3, 0, 0], [0, 0.4, 0]], "VEC3", 5126)
    anim = [{"name": "Heben", "samplers": [{"input": t, "output": tw}, {"input": t, "output": tr}],
             "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}},
                          {"sampler": 1, "target": {"node": 3, "path": "translation"}}]}]
    pfad = tmp_path / "s.glb"
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [0, 3]}], "nodes": nodes, "meshes": meshes,
                       "animations": anim})
    u = gelenke.clip_pruefen(pfad, "Heben", schritte=8, untereinander=True)["untereinander"]
    assert ["Flecken", "Ladung"] in u["starr"]
    assert ["Flecken", "Ladung"] not in u["paare"]
    assert any("Ramme" in p for p in u["paare"])


def test_clip_pruefen_ohne_ausgeblendete_knoten(tmp_path):
    """Ein per KHR_node_visibility ausgeblendeter Knoten (z. B. Zerstört-Fassung) wird nicht mitgemessen."""
    from core.dienste import gelenke
    b = demo_glb._Bau()
    meshes = [b.kasten((-0.5, 0, -0.5), (0.5, 1, 0.5))]
    nodes = [{"name": "Kasten", "mesh": 0},
             {"name": "Kasten_zerstoert", "mesh": 0, "extensions": {"KHR_node_visibility": {"visible": False}}}]
    t = b.daten("f", [0.0, 1.0], "SCALAR", 5126, True)
    tw = b.daten("3f", [[0, 0, 0], [0.2, 0, 0]], "VEC3", 5126)
    anim = [{"name": "Ruck", "samplers": [{"input": t, "output": tw}],
             "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}]}]
    pfad = tmp_path / "v.glb"
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [0, 1]}], "nodes": nodes, "meshes": meshes,
                       "animations": anim, "extensionsUsed": ["KHR_node_visibility"]})
    r = gelenke.clip_pruefen(pfad, "Ruck", schritte=4)
    assert r["bilder_mit_schnitt"] == 0
