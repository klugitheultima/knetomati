"""Zustände (Ruhe, ausgefahren …) aus Clips und Gelenken, Markierungen mit Pose, Zustands-Vorschaubilder und die
Zustandsauswahl in der 3D-Ansicht – mit neutralen Demo-GLBs (tests/demo_glb.py)."""
import json
import math
import os

import numpy as np
import pytest

from tests import demo_glb


def _ids(d):
    return [z["id"] for z in d["zustaende"]]


# ---------------------------------------------------------------------------------------------------------------- Kern
def test_zustaende_aus_clips_klappwand(tmp_path):
    from core.dienste import zustaende
    d = zustaende.ermitteln(demo_glb.klappwand(tmp_path / "k.glb"))
    assert d["quelle"] == "auto"
    assert _ids(d) == ["ruhe", "clip:ausgefahren:ende", "clip:wackeln:mitte"]
    ruhe, aus, wack = d["zustaende"]
    # Ruhe = Pose „eingeklappt“ (gleiche Stellung) – abgespielt wird die Bewegung, die dorthin führt
    assert ruhe["zusatz"] == "eingeklappt" and ruhe["abspielen"] == "einklappen"
    # „ausfahren“ endet in der Pose „ausgefahren“: ein Zustand, benannt nach der Pose, abgespielt wird „ausfahren“
    assert aus["name"] == "Ausgefahren" and aus["clip"] == "ausgefahren" and aus["abspielen"] == "ausfahren"
    # Schleife (Anfang = Ende): die Mitte ist die markante Stellung
    assert wack["name"] == "Wackeln (Mitte)" and wack["stelle"] == "mitte" and wack["zeit"] == pytest.approx(0.25)
    # „Antrieb“ dreht nur einen Knoten ohne Netz: kein eigener Zustand, aber im Abspiel-Menü
    assert "Antrieb" in [c["name"] for c in d["clips"]] and all("Antrieb" not in z["name"] for z in d["zustaende"])
    assert d["haupt"] == "clip:ausgefahren:ende"
    assert zustaende.hauptzustand(d, nur_clips=True)["name"] == "Ausgefahren"
    assert d["clip_ende"]["einklappen"] == "ruhe" and d["clip_ende"]["ausfahren"] == "clip:ausgefahren:ende"
    assert d["clip_ende"]["wackeln"] == "ruhe"


def test_zustaende_ohne_clips_aus_gelenken(tmp_path):
    from core.dienste import glb_geometrie as gg, zustaende
    g = demo_glb.fahrzeug(tmp_path / "f.glb")
    j, b = gg._chunks(g)
    j.pop("animations")
    ohne = tmp_path / "ohne.glb"
    zustaende._glb_schreiben(ohne, j, b)
    d = zustaende.ermitteln(ohne)
    namen = [z["name"] for z in d["zustaende"]]
    assert namen[0] == "Ruhe" and "Turm +90°" in namen and "Rohr +20°" in namen
    rohr = next(z for z in d["zustaende"] if z["id"] == "gelenk:Rohr")
    assert rohr["gelenke"] == {"Rohr": 20.0} and rohr["abspielen"] == "gelenke"
    assert {x["name"] for x in d["gelenke"]} == {"Turm", "Rohr"}
    assert zustaende.hauptzustand(d, nur_clips=True) is None           # Vorschaubilder nur bei Clips


def test_zustaende_ohne_bewegung_und_aus_extras(tmp_path):
    from core.dienste import zustaende
    # Modell ohne Clips und Gelenke: nur „Ruhe“ – die Ansicht blendet die Auswahl aus
    from tests.demo_glb import _Bau
    b = _Bau()
    m = b.kasten((0, 0, 0), (1, 1, 1))
    b.schreiben(tmp_path / "w.glb", {"scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "Wuerfel", "mesh": 0}], "meshes": [m]})
    d = zustaende.ermitteln(tmp_path / "w.glb")
    assert _ids(d) == ["ruhe"] and d["quelle"] == "keine" and not zustaende.hat_zustaende(tmp_path / "w.glb")
    # extras.zustaende ersetzt die Automatik (Ruhe kommt dazu, falls nicht angegeben)
    g = demo_glb.klappwand(tmp_path / "e.glb", [{"name": "halb offen", "clip": "ausfahren", "stelle": "mitte"},
                                                {"name": "ganz offen", "clip": "ausfahren"}, {"name": "kaputt", "clip": "fehlt"}])
    d = zustaende.ermitteln(g)
    assert d["quelle"] == "datei" and [z["name"] for z in d["zustaende"]] == ["Ruhe", "Halb offen", "Ganz offen"]
    assert d["zustaende"][1]["zeit"] == pytest.approx(0.25) and d["zustaende"][2]["stelle"] == "ende"


def test_partizip_und_namen():
    from core.dienste import zustaende
    assert zustaende.partizip("ausklappen") == "ausgeklappt"
    assert zustaende.partizip("Ausfahren") == "Ausgefahren"
    assert zustaende.partizip("einklappen") == "eingeklappt"
    assert zustaende.partizip("wieder_ausfahren") == "wieder ausgefahren"
    assert zustaende.partizip("Arbeiten") is None and zustaende.partizip("Schwenk") is None
    assert zustaende.slug("Halb offen (Mitte)") == "halb_offen_mitte"
    assert zustaende.bild_name("vorschau/zustand_ausgefahren_0.png") == "Ausgefahren"
    assert zustaende.bild_name("abc123__ausgeklappt.png") == "Ausgeklappt"


def test_posiertes_glb_clip_und_gelenk(tmp_path):
    from core.dienste import gelenke, glb_geometrie as gg, zustaende
    g = demo_glb.klappwand(tmp_path / "k.glb")
    vorher = g.read_bytes()
    d = zustaende.ermitteln(g)
    p = zustaende.posiertes_glb(g, zustaende.hauptzustand(d), tmp_path / "pos.glb")
    assert g.read_bytes() == vorher                                    # Original unberührt
    j, _ = gg._chunks(p)
    assert "animations" not in j
    assert np.allclose(j["nodes"][1]["rotation"], [0, 0, 0, 1], atol=1e-6)    # Flügel offen
    # Gelenk: Rohr am Turm +20°, Turm +90° – Weltlage über die Kette
    f = demo_glb.fahrzeug(tmp_path / "f.glb")
    p2 = zustaende.posiertes_glb(f, {"art": "gelenke", "gelenke": {"Turm": 90.0, "Rohr": 20.0}}, tmp_path / "pos2.glb")
    j2, _ = gg._chunks(p2)
    eltern = gelenke._eltern(j2["nodes"])
    trs = zustaende._ruhe_trs(j2["nodes"])
    welt = gelenke._weltmatrizen(j2["nodes"], eltern, trs)
    rohr_spitze = welt[2] @ np.array([0, 0, -3, 1.0])
    # Turm um 90° um Y: das Rohr zeigt nach −X statt −Z; +20° um X hebt bzw. senkt die Spitze
    assert rohr_spitze[0] < -2.5 and abs(rohr_spitze[2]) < 0.2 and abs(rohr_spitze[1] - 1.32) > 0.5


def test_markierung_speichert_pose(tmp_path):
    from core.dienste import versionen, zustaende
    alt = versionen.markierung_hinzu(tmp_path, "alt", [0, 0, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    assert "pose" not in alt
    d = zustaende.ermitteln(demo_glb.klappwand(tmp_path / "k.glb"))
    aus = d["zustaende"][1]
    neu = versionen.markierung_hinzu(tmp_path, "Flügelkante", [0.5, 0.5, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]},
                                     pose=zustaende.pose_von(aus))
    liste = json.loads((tmp_path / "markierungen.json").read_text())
    assert liste[1]["pose"]["name"] == "Ausgefahren" and liste[1]["pose"]["clip"] == "ausgefahren" and neu["pose"]["stelle"] == "ende"
    assert zustaende.finden(d, liste[1]["pose"])["id"] == aus["id"]
    assert zustaende.finden(d, None)["id"] == "ruhe" and zustaende.pose_von(d["zustaende"][0]) is None
    assert zustaende.gleich(None, None) and not zustaende.gleich(None, liste[1]["pose"])
    assert zustaende.gleich(liste[1]["pose"], zustaende.pose_von(aus))


def test_zustandsbilder_cache_und_reihenfolge(tmp_path, werkstatt_tmp):
    from core.dienste import zustaende
    from app.ui import entscheidung
    vd = tmp_path / "v1"
    (vd / "vorschau").mkdir(parents=True)
    g = demo_glb.klappwand(vd / "modell.glb")
    for n in ("ansicht_0.png", "ansicht_1.png"):
        (vd / "vorschau" / n).write_bytes(b"png")
    assert zustaende.vorschau_bilder(vd) == []
    c = zustaende.cache_bild(g, "Ausgefahren")
    assert werkstatt_tmp in c.parents and c.name.endswith("__ausgefahren.png") and vd not in c.parents
    c.parent.mkdir(parents=True)
    c.write_bytes(b"png")
    assert zustaende.vorschau_bilder(vd) == [c]
    assert [p.name for p in entscheidung.bilder_der_version(vd)] == ["ansicht_0.png", c.name, "ansicht_1.png"]
    assert entscheidung.ist_zustandsbild(c) and not entscheidung.ist_zustandsbild(vd / "vorschau" / "ansicht_0.png")
    # Ändert sich die GLB, gilt das alte Bild nicht mehr
    st = g.stat()
    os.utime(g, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    assert zustaende.vorschau_bilder(vd) == []
    # Ein Bild aus der Blender-Vorschau der Version geht vor
    (vd / "vorschau" / "zustand_ausgefahren_0.png").write_bytes(b"png")
    assert [p.name for p in zustaende.vorschau_bilder(vd)] == ["zustand_ausgefahren_0.png"]
    assert [p.name for p in entscheidung.bilder_der_version(vd)] == ["ansicht_0.png", "zustand_ausgefahren_0.png", "ansicht_1.png"]


def test_blender_vorschau_rendert_zustand_dazu(tmp_path, monkeypatch):
    from core.dienste import glb_geometrie as gg
    from core.motoren import blender
    aufrufe = []

    def fake(skript, glb, prefix, winkel, px, oben, **kw):
        aufrufe.append((skript, str(glb), str(prefix), winkel))
        j, _ = gg._chunks(glb)
        aufrufe[-1] += (j.get("animations") is None, j["nodes"][1].get("rotation") if len(j["nodes"]) > 1 else None)
        return {"dateien": [f"{prefix}_{i}.png" for i, _ in enumerate(str(winkel).split(","))]}
    monkeypatch.setattr(blender, "ausfuehren", fake)
    g = demo_glb.klappwand(tmp_path / "modell.glb")
    dateien = blender.vorschau(g, tmp_path / "vorschau" / "ansicht", (30, 150))
    assert [p.name for p in dateien] == ["ansicht_0.png", "ansicht_1.png", "zustand_ausgefahren_0.png"]
    assert aufrufe[0][1] == str(g) and aufrufe[1][1] != str(g)          # zweiter Lauf: posierte Kopie
    assert aufrufe[1][4] is True and np.allclose(aufrufe[1][5], [0, 0, 0, 1], atol=1e-6)
    # Modell ohne Clips: kein Zusatzbild; zustand=False schaltet es ab
    aufrufe.clear()
    from tests.demo_glb import _Bau
    b = _Bau()
    b.schreiben(tmp_path / "w.glb", {"scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "W", "mesh": 0}],
                                     "meshes": [b.kasten((0, 0, 0), (1, 1, 1))]})
    assert len(blender.vorschau(tmp_path / "w.glb", tmp_path / "w" / "ansicht", (30,))) == 1 and len(aufrufe) == 1
    assert len(blender.vorschau(g, tmp_path / "x" / "ansicht", (30,), zustand=False)) == 1


# ---------------------------------------------------------------------------------------------------------- Oberfläche
def _quat_winkel(q, ziel):
    d = abs(sum(a * b for a, b in zip(q, ziel)))
    return math.degrees(2 * math.acos(min(1.0, d)))


def test_zustaende_in_der_3d_ansicht(tmp_path, werkstatt_tmp):
    from tests.test_gui import FakeWarteschlange, warte
    from app.hauptfenster import Hauptfenster
    from core.dienste import projekte, versionen, zustaende
    p = projekte.anlegen("Demo", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Ausrüstung")
    m = projekte.modell_anlegen(p, b, "Klappwand")
    n1, vd1 = projekte.neue_version(p, b, m)
    demo_glb.klappwand(vd1 / "modell.glb")
    n2, vd2 = projekte.neue_version(p, b, m)
    demo_glb.klappwand(vd2 / "modell.glb")
    versionen.manifest_schreiben(vd2, {"quelle": "skript", "status": "abnahme"})
    f = Hauptfenster(warteschlange_fabrik=FakeWarteschlange, autostart=False)
    f.resize(1600, 950)
    f.show()
    try:
        k = f.kontext
        f.aktualisiere_projektliste()
        k.setze_projekt(p)
        k.aktualisieren()
        k.waehle(b, m, n2)
        f.zeige("ansicht")
        s = f.seiten["ansicht"]
        a3 = s.ansicht
        assert warte(lambda: a3.hat_webgl() is not None, 15)
        if not a3.hat_webgl():
            pytest.skip("WebGL nicht verfügbar")
        geladen = []
        a3.geladen.connect(geladen.append)
        s.neu()
        assert warte(lambda: geladen, 15)

        def js(code):
            r = []
            a3.js_wert(code, r.append)
            warte(lambda: r, 5)
            return json.loads(r[0]) if r and isinstance(r[0], str) else (r[0] if r else None)

        def fluegel(seite="a"):
            return js(f"JSON.stringify(viewer.zustandProbe('Fluegel_L', '{seite}'))")["quat"]
        # Leiste sichtbar, Chips aus den Clips, Ruhe gewählt
        assert not s.zustand_leiste.isHidden()
        texte = [x.text() for x in s.zustand_segment.knoepfe]
        assert texte == ["Ruhe · eingeklappt", "Ausgefahren", "Wackeln (Mitte)"] and s.zustand_segment.index() == 0
        assert s.b_abspielen.isEnabled() and "einklappen" in s.z_hinweis.text()
        kam = js("JSON.stringify(viewer.kameraInfo())")
        zu = demo_glb._quat((0, 1, 0), -90)
        assert _quat_winkel(fluegel(), zu) < 1
        # Klick auf „Ausgefahren“: weicher Übergang (erst unterwegs, dann offen), Kamera bleibt
        s.zustand_segment.knoepfe[1].click()
        assert s.zustand()["name"] == "Ausgefahren"
        warte(sek=0.15)
        unterwegs = _quat_winkel(fluegel(), [0, 0, 0, 1])
        assert warte(lambda: _quat_winkel(fluegel(), [0, 0, 0, 1]) < 1, 5)
        assert unterwegs > 1                                            # nicht gesprungen
        assert js("JSON.stringify(viewer.kameraInfo())") == kam
        # Neue Version desselben Modells: Zustand bleibt
        k.version = n1
        s.neu()
        assert warte(lambda: len(geladen) >= 2, 15)
        warte(sek=0.3)
        assert s.zustand()["name"] == "Ausgefahren" and _quat_winkel(fluegel(), [0, 0, 0, 1]) < 1
        k.version = n2
        s.neu()
        assert warte(lambda: len(geladen) >= 3, 15)
        # Vergleich v2/v1: auch die rechte Seite steht ausgefahren – nebeneinander und beim Wischen
        assert s.vergleich_starten(n1)
        assert warte(lambda: js("JSON.stringify(viewer.vergleichInfo())")["geladen"], 15)
        warte(sek=0.3)
        assert _quat_winkel(fluegel("b"), [0, 0, 0, 1]) < 1
        s._vgl_art("wischen")
        s.zustand_waehlen("ruhe")
        assert warte(lambda: _quat_winkel(fluegel("b"), zu) < 1 and _quat_winkel(fluegel("a"), zu) < 1, 5)
        f.grab().save(str(tmp_path / "vergleich.png"))
        s._vergleich_beenden()
        # Markierung im Zustand „Ausgefahren“: Pose wird mitgespeichert, Klick auf den Wunsch stellt sie wieder her
        s.zustand_waehlen("clip:ausgefahren:ende", weich=False)
        s._markiert([-0.5, 0.5, 0.0], {"pos": [2, 2, -3], "ziel": [0, 0.5, 0]})
        s.neu_text.setText("Kante der Klappe dicker")
        s._marke_anlegen()
        liste = versionen.markierungen_lesen(vd2)
        assert liste[-1]["pose"]["name"] == "Ausgefahren"
        s.zustand_waehlen("ruhe", weich=False)
        assert js("document.querySelectorAll('.m3d.anderePose').length") == 1        # gehört zu einem anderen Zustand
        s._springe(s._marken[-1])
        assert s.zustand()["name"] == "Ausgefahren" and s.zustand_segment.index() == 1
        assert warte(lambda: _quat_winkel(fluegel(), [0, 0, 0, 1]) < 1, 5)
        assert js("document.querySelectorAll('.m3d.anderePose').length") == 0
        # ▶ Bewegung abspielen (UI13: über die Clip-Leiste, dieselben Viewer-Befehle wie der Prüfstand):
        # spielt „ausfahren“ einmal und bleibt danach ausgefahren
        s._zustand_abspielen()
        assert s.b_abspielen.property("laeuft") and s.b_abspielen.text() == "❚❚"
        assert warte(lambda: js("JSON.stringify(viewer.clipInfo())")["name"] == "ausfahren", 3)
        assert warte(lambda: not s.b_abspielen.property("laeuft"), 8)
        warte(sek=0.2)
        assert _quat_winkel(fluegel(), [0, 0, 0, 1]) < 1 and s.b_abspielen.text().startswith("▶")
        # Aus dem Menü „einklappen“: danach steht „Ruhe“
        s._zustand_abspielen("einklappen")
        assert s.zustand()["id"] == "ruhe"
        assert warte(lambda: not s.b_abspielen.property("laeuft"), 8)
        assert _quat_winkel(fluegel(), zu) < 1
        # Bewegungs-Schublade: Zustände ruhen (Ruhe, gesperrt), danach wieder frei
        s.zustand_waehlen("clip:ausgefahren:ende", weich=False)
        s.bewegung_starten()
        assert s.zustand()["id"] == "ruhe" and not s.zustand_leiste.isEnabled()
        s.schublade.schliessen()
        assert s.zustand_leiste.isEnabled()
        # Zustandsbild für „Entscheiden“: landet im Cache der Werkstatt, nicht im Versionsordner
        cache = zustaende.cache_bild(vd2 / "modell.glb", "Ausgefahren")
        assert warte(lambda: cache.is_file(), 10)
        assert not list((vd2 / "vorschau").glob("zustand_*")) if (vd2 / "vorschau").is_dir() else True
        from PySide6.QtGui import QImage
        img = QImage(str(cache))
        assert img.width() == 512 and img.height() == 512
        f.zeige("abnahme")
        warte(sek=0.5)
        ab = f.seiten["abnahme"]
        from app.ui.ansicht_abnahme import EntscheidKachel
        kacheln = ab.findChildren(EntscheidKachel)
        assert kacheln and kacheln[0].zustand is not None and "Ausgefahren" in kacheln[0].zustand.toolTip()
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)


def test_modell_ohne_zustaende_zeigt_keine_leiste(tmp_path):
    from tests.test_gui import FakeWarteschlange, warte
    from app.hauptfenster import Hauptfenster
    from core.dienste import projekte
    from tests.demo_glb import _Bau
    p = projekte.anlegen("Demo", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Teile")
    m = projekte.modell_anlegen(p, b, "Würfel")
    n, vd = projekte.neue_version(p, b, m)
    bau = _Bau()
    bau.schreiben(vd / "modell.glb", {"scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "W", "mesh": 0}],
                                      "meshes": [bau.kasten((0, 0, 0), (1, 1, 1))]})
    f = Hauptfenster(warteschlange_fabrik=FakeWarteschlange, autostart=False)
    f.show()
    try:
        k = f.kontext
        f.aktualisiere_projektliste()
        k.setze_projekt(p)
        k.aktualisieren()
        k.waehle(b, m, n)
        f.zeige("ansicht")
        s = f.seiten["ansicht"]
        s.neu()
        assert s.zustand_leiste.isHidden() and s.zustand_pose() is None
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)
