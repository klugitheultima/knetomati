"""KW1: Bedienung der 3D-Ansicht.
1. W A S D in der normalen Ansicht schieben Kamera samt Ziel waagerecht (relativ zur Blickrichtung, Tempo nach Modellgröße,
   Umschalt schneller) – nur mit Fokus in der 3D-Ansicht, nicht beim Tippen in Textfeldern.
2. Begehen startet dort, wohin die Orbit-Kamera schaut, auf der obersten begehbaren Fläche darunter (kein Fallen);
   ist darunter nichts, wie bisher vor dem Modell.
3. Jetpack: springen, in der Luft nochmal Sprungtaste → steigt, solange gehalten, ohne Grenze; loslassen → fällt.
4. Wunsch-Eingabe nach dem Setzen einer Stelle lässt sich ohne Wunsch schließen: ✕, Abbrechen, Esc, Klick daneben
   (mit Text oder laufendem Diktat erst nach Rückfrage „Verwerfen“ / „Weiter schreiben“); die Stelle wird verworfen,
   ein laufendes Diktat sauber beendet und verworfen.
Offscreen, nur synthetische Kästen."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from tests.test_gui import fenster, modell_mit_version, warte, ws  # noqa: F401
from tests.test_ui9 import _aufnahme, mikro  # noqa: F401
from tests.test_ui13 import _js, _laden


def _szene(teile):
    """Mehrere Kästen (lo, hi) als eigene Knoten in einer GLB."""
    def bau(pfad: Path):
        from tests.test_grundriss import _Haus
        b = _Haus()
        meshes = [b.kasten(lo, hi) for lo, hi in teile]
        b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": list(range(len(meshes)))}],
                           "nodes": [{"name": f"Teil{i}", "mesh": i} for i in range(len(meshes))], "meshes": meshes})
        return Path(pfad)
    return bau


_kiste = _szene([((-1.2, 0, -0.6), (1.2, 1.4, 0.6))])
# Grundplatte 0,2 m, darauf eine hohe Plattform (Oberkante 3 m)
_buehne = _szene([((-6, 0, -6), (6, 0.2, 6)), ((1, 0.2, 1), (4, 3.0, 4))])


def _info(a3):
    return _js(a3, "JSON.stringify(viewer.orbitInfo())")


def _ego(a3):
    return _js(a3, "JSON.stringify(viewer.egoInfo())")


# ---------------------------------------------------------------------------------------------- 1. W A S D
def test_wasd_schiebt_die_normale_ansicht(fenster, ws):
    s, a3, _ = _laden(fenster, _kiste, "Kiste")
    _js(a3, "viewer.kamera([3, 2, -4], [0, 0.7, 0]); 1")
    vor = _info(a3)
    tempo = _js(a3, "viewer.orbitTempo()")
    assert tempo == pytest.approx(2.4 * 0.6, rel=1e-3)                 # nach Modellgröße
    blick = [vor["ziel"][0] - vor["pos"][0], vor["ziel"][2] - vor["pos"][2]]
    n = math.hypot(*blick)
    blick = [blick[0] / n, blick[1] / n]

    def fahre(taste, sek=0.5, schnell=False):
        a = _info(a3)
        if schnell:
            _js(a3, "viewer.orbitTaste('ShiftLeft', true); 1")
        _js(a3, f"viewer.orbitTaste('{taste}', true); viewer.orbitSchritt({sek}); viewer.orbitTaste('{taste}', false); "
                "viewer.orbitTaste('ShiftLeft', false); 1")
        b = _info(a3)
        d = [b["ziel"][i] - a["ziel"][i] for i in range(3)]
        dp = [b["pos"][i] - a["pos"][i] for i in range(3)]
        assert dp == pytest.approx(d, abs=1e-6)                            # Kamera und Ziel gleich verschoben
        assert d[1] == pytest.approx(0, abs=1e-9)                          # waagerecht
        return d

    d = fahre("KeyW")
    assert math.hypot(d[0], d[2]) == pytest.approx(tempo * 0.5, rel=1e-3)
    assert d[0] * blick[0] + d[2] * blick[1] == pytest.approx(tempo * 0.5, rel=1e-3)     # vorwärts = Blickrichtung
    d = fahre("KeyS")
    assert d[0] * blick[0] + d[2] * blick[1] == pytest.approx(-tempo * 0.5, rel=1e-3)
    d = fahre("KeyD")
    rechts = [-blick[1], blick[0]]
    assert d[0] * rechts[0] + d[2] * rechts[1] == pytest.approx(tempo * 0.5, rel=1e-3)
    assert d[0] * blick[0] + d[2] * blick[1] == pytest.approx(0, abs=1e-6)
    d = fahre("KeyA", schnell=True)
    assert d[0] * rechts[0] + d[2] * rechts[1] == pytest.approx(-tempo * 1.5, rel=1e-3)  # Umschalt = 3×
    # Draufsicht: W schiebt nach „oben im Bild“, nicht ins Leere
    _js(a3, "viewer.kamera([0, 8, -0.0001], [0, 0, 0]); 1")
    d = fahre("KeyW")
    assert math.hypot(d[0], d[2]) == pytest.approx(tempo * 0.5, rel=1e-3)


def test_wasd_ueber_echte_tasten_nur_mit_fokus_im_bild(fenster, ws):
    s, a3, _ = _laden(fenster, _kiste, "Kiste")
    vor = _info(a3)
    # echte Tastatur-Ereignisse im Bild: Taste gedrückt halten → die Bildschleife schiebt
    _js(a3, "window.dispatchEvent(new KeyboardEvent('keydown', {code: 'KeyW', key: 'w'})); 1")
    assert _info(a3)["tasten"] == ["vor"]
    warte(sek=0.4)
    _js(a3, "window.dispatchEvent(new KeyboardEvent('keyup', {code: 'KeyW', key: 'w'})); 1")
    nach = _info(a3)
    assert nach["tasten"] == [] and nach["ziel"] != pytest.approx(vor["ziel"], abs=1e-3)
    assert not _js(a3, "JSON.stringify(viewer.egoTipp())")["sichtbar"]          # kein „nur beim Begehen“-Hinweis mehr
    # Tippen in einem Eingabefeld der Seite zählt nicht
    _js(a3, "(() => { const i = document.createElement('input'); i.id = 'probe'; document.body.appendChild(i); i.focus();"
            " i.dispatchEvent(new KeyboardEvent('keydown', {code: 'KeyD', key: 'd', bubbles: true})); return 1; })()")
    assert _info(a3)["tasten"] == []
    _js(a3, "document.getElementById('probe').remove(); 1")
    # Tippen in einem Textfeld des Programms (Wunsch) schiebt die Ansicht nicht
    s._markiert([0.1, 1.4, 0.1], {"pos": [2, 2, 3], "ziel": [0, 0.7, 0]})
    warte(sek=0.2)
    a = _info(a3)
    QTest.keyClicks(s.neu_text, "wasd")
    warte(sek=0.3)
    assert s.neu_text.text() == "wasd"
    b = _info(a3)
    assert b["tasten"] == [] and b["ziel"] == pytest.approx(a["ziel"], abs=1e-9)
    # beim Begehen gehören W A S D dem Laufen – die Orbit-Steuerung schiebt nicht
    s.b_ego.click()
    assert _js(a3, "JSON.stringify(viewer.orbitTaste('KeyW', true))") == ["vor"]
    e0 = _ego(a3)
    _js(a3, "viewer.orbitSchritt(0.5); viewer.orbitTaste('KeyW', false); 1")
    assert _ego(a3)["pos"] == pytest.approx(e0["pos"], abs=1e-9)
    s.b_ego.click()


def test_hilfezeile_nennt_wasd(fenster, ws):
    s, a3, _ = _laden(fenster, _kiste, "Kiste")
    assert "W A S D = schieben" in s.info.text()


# ---------------------------------------------------------------------------------------------- 2. Startpunkt
def test_begehen_startet_am_blickpunkt_auf_der_flaeche_darunter(fenster, ws):
    s, a3, _ = _laden(fenster, _buehne, "Buehne")
    # Kamera hoch über der Plattform, Blick schräg nach unten auf ihre Mitte: oben auf der Plattform absetzen
    _js(a3, "viewer.kamera([2.5, 25, -6], [2.5, 3.0, 2.5]); 1")
    s.b_ego.click()
    e = _ego(a3)
    assert e["start"] == "blick" and e["fuss"] == pytest.approx(3.0, abs=1e-3) and e["amBoden"]
    assert e["pos"][1] == pytest.approx(3.0 + e["augenhoehe"], abs=1e-3)
    assert 1 < e["pos"][0] < 4 and 1 < e["pos"][2] < 4
    assert abs(e["yaw"]) < 1.0                                            # Blickrichtung wie die Kamera (+Z)
    e = _js(a3, "JSON.stringify(viewer.egoSchritt(1.0))")
    assert e["fuss"] == pytest.approx(3.0, abs=1e-3) and e["amBoden"]     # fällt nicht
    s.b_ego.click()
    # Blick auf die Grundplatte neben der Plattform: steht auf der Platte (0,2 m), auch bei hoher Kamera
    _js(a3, "viewer.kamera([-3, 40, -3.5], [-3, 0.2, -3]); 1")
    s.b_ego.click()
    e = _ego(a3)
    assert e["start"] == "blick" and e["fuss"] == pytest.approx(0.2, abs=1e-3)
    assert e["pos"][0] == pytest.approx(-3, abs=0.05) and e["pos"][2] == pytest.approx(-3, abs=0.05)
    s.b_ego.click()
    # Blick auf die Seitenwand der Plattform: davor auf der Platte, nicht in der Wand
    _js(a3, "viewer.kamera([2.5, 1.5, -5], [2.5, 1.5, 2.5]); 1")
    s.b_ego.click()
    e = _ego(a3)
    assert e["start"] == "blick" and e["fuss"] == pytest.approx(0.2, abs=1e-3)
    assert e["pos"][2] <= 1 - e["radius"] + 1e-3
    s.b_ego.click()


def test_begehen_ohne_flaeche_darunter_wie_bisher(fenster, ws):
    s, a3, _ = _laden(fenster, _kiste, "Kiste")
    _js(a3, "viewer.kamera([400, 30, 400], [400, 0, 401]); 1")       # schaut weit weg ins Leere
    s.b_ego.click()
    e = _ego(a3)
    assert e["start"] == "vorne" and e["pos"][2] < -0.6 and e["fuss"] == pytest.approx(0, abs=1e-3)
    s.b_ego.click()
    # Auswahl „vorne“ (alter Start) bleibt erreichbar
    _js(a3, "viewer.kamera([3, 2, -4], [0, 0.7, 0]); viewer.egoStartArt('vorne'); 1")
    s.b_ego.click()
    assert _ego(a3)["start"] == "vorne"
    s.b_ego.click()


# ---------------------------------------------------------------------------------------------- 3. Jetpack
def test_jetpack_in_der_luft_nochmal_springen(fenster, ws):
    s, a3, _ = _laden(fenster, _buehne, "Buehne")
    _js(a3, "viewer.kamera([-3, 30, -3.5], [-3, 0.2, -3]); 1")
    s.b_ego.click()
    assert _ego(a3)["fuss"] == pytest.approx(0.2, abs=1e-3)
    assert "Jetpack" in s.ego_text.text()
    st = _js(a3, "JSON.stringify(document.getElementById('ego_status').textContent)")
    assert "Jetpack" in st
    # Leertaste gehalten, ohne erneut zu drücken: nur ein normaler Sprung (≈ 0,5 m)
    e = _js(a3, "viewer.egoTaste('Space', true); JSON.stringify(viewer.egoSchritt(0.3))")
    assert not e["jetpack"] and 0.2 < e["fuss"] < 0.75
    _js(a3, "viewer.egoTaste('Space', false); viewer.egoSchritt(1.0); 1")
    assert _ego(a3)["amBoden"]
    # springen, loslassen, in der Luft nochmal: Jetpack, steigt ohne Grenze
    _js(a3, "viewer.egoTaste('Space', true); viewer.egoSchritt(0.1); viewer.egoTaste('Space', false); viewer.egoSchritt(0.05);"
            " viewer.egoTaste('Space', true); 1")
    e = _js(a3, "JSON.stringify(viewer.egoSchritt(2.0))")
    assert e["jetpack"] and e["fuss"] > 5
    e = _js(a3, "JSON.stringify(viewer.egoSchritt(10.0))")
    assert e["jetpack"] and e["fuss"] > 30                              # keine Obergrenze
    # loslassen: fällt normal und landet auf der Platte
    e = _js(a3, "viewer.egoTaste('Space', false); JSON.stringify(viewer.egoSchritt(0.2))")
    assert not e["jetpack"] and not e["amBoden"]
    hoch = e["fuss"]
    e = _js(a3, "JSON.stringify(viewer.egoSchritt(0.3))")
    assert e["fuss"] < hoch
    e = _js(a3, "JSON.stringify(viewer.egoSchritt(6.0))")
    assert e["amBoden"] and e["fuss"] == pytest.approx(0.2, abs=1e-3) and not e["jetpack"]
    # über die Plattform fliegen und dort landen
    _js(a3, "viewer.egoTaste('Space', true); viewer.egoSchritt(0.1); viewer.egoTaste('Space', false); viewer.egoSchritt(0.05);"
            " viewer.egoTaste('Space', true); viewer.egoSchritt(1.5); viewer.egoTaste('Space', false); 1")
    _js(a3, "viewer.egoSetzen([2.5, viewer.egoInfo().pos[1], 2.5], [2.5, viewer.egoInfo().pos[1], 5]); 1")
    _js(a3, "viewer.egoKollision(true); viewer.egoSchritt(4.0); 1")
    e = _ego(a3)
    assert e["amBoden"] and e["fuss"] == pytest.approx(3.0, abs=1e-3)
    s.b_ego.click()


# ---------------------------------------------------------------------------------------------- 4. Wunsch abbrechen
def _wunsch_fenster(fenster, ws):
    pid, b, m, n, vd = modell_mit_version(ws)
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    gesendet = []
    s.ansicht.setze_markierungen = lambda liste: gesendet.append(list(liste))
    warte(sek=0.2)
    return s, vd, gesendet


def _setzen(s):
    s._markiert([0.1, 0.2, 0.3], {"pos": [2, 2, 2], "ziel": [0, 0, 0]})
    warte(sek=0.1)
    assert s.neu_box.isVisible() and s._neu_punkt is not None


def _verworfen(s, vd, gesendet):
    from core.dienste import versionen
    assert s.neu_box.isHidden() and s._neu_punkt is None and not s._neu_allgemein
    assert s.neu_text.text() == ""
    assert versionen.markierungen_lesen(vd) == []
    assert all(x.get("text") != "(neu)" for x in gesendet[-1])         # der „(neu)“-Marker ist weg


def test_wunsch_eingabe_schliessen_ohne_wunsch(fenster, ws):
    s, vd, gesendet = _wunsch_fenster(fenster, ws)
    # ✕
    _setzen(s)
    assert any(x.get("text") == "(neu)" for x in gesendet[-1])
    s.b_wunsch_weg.click()
    _verworfen(s, vd, gesendet)
    # Abbrechen (auch mit Text: der Text wird verworfen)
    _setzen(s)
    s.neu_text.setText("doch nicht")
    s.b_wunsch_abbrechen.click()
    _verworfen(s, vd, gesendet)
    # Esc im Feld
    _setzen(s)
    s.neu_text.setFocus()
    QTest.keyClick(s.neu_text, Qt.Key_Escape)
    _verworfen(s, vd, gesendet)
    # allgemeiner Wunsch (ohne Stelle) lässt sich genauso schließen
    s.allgemeiner_wunsch()
    warte(sek=0.1)
    assert s.neu_box.isVisible() and s._neu_allgemein
    QTest.keyClick(s.neu_text, Qt.Key_Escape)
    _verworfen(s, vd, gesendet)


def _fensterklick(fenster, w, p=QPoint(5, 5), bis=None):
    """Klick (bzw. Ziehen bis ``bis``) wie mit der echten Maus: über das Fenster, Qt sucht das Widget selbst."""
    win, q = fenster.windowHandle(), w.mapTo(fenster, p)
    QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, q)
    if bis is not None:
        q = w.mapTo(fenster, bis)
        QTest.mouseMove(win, q)
    QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, q)
    warte(sek=0.1)


def _antworten(monkeypatch, *antworten):
    """Rückfrage „Wunsch verwerfen?“ nicht blockierend: liefert der Reihe nach die Antworten, merkt sich die Fragen."""
    from app.ui import entscheidung
    fragen, rest = [], list(antworten)

    def frage(_parent, titel, text, ja, nein="Abbrechen"):
        fragen.append((titel, text, ja, nein))
        return rest.pop(0)
    monkeypatch.setattr(entscheidung, "frage", frage)
    return fragen


def test_klick_daneben_schliesst_leere_eingabe(fenster, ws, monkeypatch):
    fragen = _antworten(monkeypatch, False)
    s, vd, gesendet = _wunsch_fenster(fenster, ws)
    _setzen(s)
    assert s._daneben.aktiv
    # Klick in die Eingabe selbst (Feld) schließt nicht
    _fensterklick(fenster, s.neu_text)
    assert s.neu_box.isVisible()
    # Ziehen daneben (z. B. Ansicht drehen) ist kein Klick
    ziel = s.versionen.viewport()
    assert fenster.childAt(ziel.mapTo(fenster, QPoint(5, 5))) is ziel
    _fensterklick(fenster, ziel, bis=QPoint(60, 40))
    assert s.neu_box.isVisible()
    assert fragen == []
    # mit Text: Rückfrage – „Weiter schreiben“ lässt alles, wie es war
    s.neu_text.setText("Kante weicher")
    _fensterklick(fenster, ziel)
    assert warte(lambda: fragen, 2)
    titel, text, ja, nein = fragen[0]
    assert "verwerfen" in text and "geht verloren" in text and ja == "Verwerfen" and nein == "Weiter schreiben"
    assert s.neu_box.isVisible() and s._neu_punkt is not None and s.neu_text.text() == "Kante weicher"
    # leer: Klick daneben schließt ohne Rückfrage und verwirft die Stelle
    s.neu_text.clear()
    _fensterklick(fenster, ziel)
    _verworfen(s, vd, gesendet)
    assert len(fragen) == 1
    # danach ist der Wächter aus (keine offene Eingabe)
    assert not s._daneben.aktiv


def test_klick_daneben_mit_text_verwerfen_nach_rueckfrage(fenster, ws, monkeypatch):
    fragen = _antworten(monkeypatch, True)
    s, vd, gesendet = _wunsch_fenster(fenster, ws)
    _setzen(s)
    s.neu_text.setText("Kante weicher")
    _fensterklick(fenster, s.versionen.viewport())
    assert warte(lambda: s.neu_box.isHidden(), 2) and len(fragen) == 1
    _verworfen(s, vd, gesendet)
    # ✕, Abbrechen und Esc fragen nicht – auch mit Text
    for schliessen in (lambda: s.b_wunsch_weg.click(), lambda: s.b_wunsch_abbrechen.click(),
                       lambda: QTest.keyClick(s.neu_text, Qt.Key_Escape)):
        _setzen(s)
        s.neu_text.setText("etwas")
        schliessen()
        _verworfen(s, vd, gesendet)
    assert len(fragen) == 1


def test_klick_daneben_waehrend_diktat_fragt(fenster, ws, monkeypatch, mikro):
    """Laufendes Diktat (Feld noch leer): Rückfrage. „Weiter schreiben“ – die Aufnahme läuft weiter und fügt danach
    normal ein. „Verwerfen“ – Aufnahme beendet, nichts eingefügt."""
    from core.dienste import versionen
    fragen = _antworten(monkeypatch, False, True)
    s, vd, gesendet = _wunsch_fenster(fenster, ws)
    _setzen(s)
    k = s.neu_text._diktat_knopf
    _aufnahme(k)
    _fensterklick(fenster, s.versionen.viewport())
    assert warte(lambda: len(fragen) == 1, 2)
    warte(sek=0.1)
    assert s.neu_box.isVisible() and k.isChecked() and mikro.laeuft and mikro.stops == 0   # weiter aufnehmen
    _fensterklick(fenster, s.versionen.viewport())
    assert warte(lambda: len(fragen) == 2 and s.neu_box.isHidden(), 2)
    assert not mikro.laeuft and mikro.stops == 1
    mikro.ergebnis = "das soll nirgends landen"
    mikro.frei.set()
    assert warte(lambda: not k.aktiv(), 3)
    warte(sek=0.2)
    assert s.neu_text.text() == "" and versionen.markierungen_lesen(vd) == []


def test_abbrechen_beendet_laufendes_diktat_sauber(fenster, ws, mikro):
    from core.dienste import versionen
    s, vd, gesendet = _wunsch_fenster(fenster, ws)
    _setzen(s)
    k = s.neu_text._diktat_knopf
    _aufnahme(k)
    assert mikro.laeuft
    s.b_wunsch_abbrechen.click()
    warte(sek=0.1)
    assert not mikro.laeuft and mikro.stops == 1                      # Mikrofon zu
    assert s.neu_box.isHidden() and s._neu_punkt is None
    mikro.ergebnis = "das soll nirgends landen"
    mikro.frei.set()
    assert warte(lambda: not k.aktiv(), 3)
    warte(sek=0.2)
    assert s.neu_text.text() == "" and versionen.markierungen_lesen(vd) == []
    assert k.isEnabled() and not k.isChecked() and k.text() == "🎤"
    # das nächste Diktat fügt wieder normal ein
    _setzen(s)
    mikro.frei.clear()
    mikro.ergebnis = "Griff kürzer"
    _aufnahme(k)
    k.setChecked(False)
    mikro.frei.set()
    assert warte(lambda: s.neu_text.text() == "Griff kürzer", 3)


def test_abbrechen_waehrend_speichern_mit_diktat(fenster, ws, mikro):
    """„＋ Wunsch speichern“ während des Diktats merkt das Speichern vor – Esc danach verwirft beides."""
    from core.dienste import versionen
    s, vd, gesendet = _wunsch_fenster(fenster, ws)
    _setzen(s)
    k = s.neu_text._diktat_knopf
    _aufnahme(k)
    s.b_marke.click()
    warte(sek=0.1)
    assert k._danach is not None and not s.b_marke.isEnabled()
    QTest.keyClick(s.neu_text, Qt.Key_Escape)
    warte(sek=0.1)
    assert k._danach is None and s.b_marke.isEnabled() and s.b_marke.text() == "＋ Wunsch speichern"
    mikro.frei.set()
    assert warte(lambda: not k.aktiv(), 3)
    warte(sek=0.2)
    assert versionen.markierungen_lesen(vd) == [] and s.neu_text.text() == ""


def test_pruefstand_wunsch_schliessen(fenster, ws):
    s, a3, _ = _laden(fenster, _kiste, "Kiste")
    s.pruefstand_starten()
    ps = s.pruefstand
    s._markiert([0.1, 1.4, 0.1], {"pos": [2, 2, 3], "ziel": [0, 0.7, 0]})
    assert warte(lambda: ps.neu_box.isVisibleTo(ps), 3)
    ps.b_abbrechen.click()
    assert ps.neu_box.isHidden() and s._neu_punkt is None
    s._markiert([0.1, 1.4, 0.1], {"pos": [2, 2, 3], "ziel": [0, 0.7, 0]})
    assert warte(lambda: ps.neu_box.isVisibleTo(ps), 3)
    ps.neu_text.setFocus()
    QTest.keyClick(ps.neu_text, Qt.Key_Escape)
    assert ps.neu_box.isHidden() and s._neu_punkt is None
    s._markiert([0.1, 1.4, 0.1], {"pos": [2, 2, 3], "ziel": [0, 0.7, 0]})
    ps.b_neu_weg.click()
    assert ps.neu_box.isHidden() and s._neu_punkt is None


def test_neue_dateien_ohne_private_namen():
    wurzel = Path(__file__).resolve().parent.parent
    for rel in ("app/ansicht3d/web/ego.js", "app/ansicht3d/web/viewer.js", "app/ui/ansicht_3d.py", "app/ui/pruefstand.py",
                "app/ui/diktat_knopf.py", "tests/test_kw1.py"):
        text = (wurzel / rel).read_text(encoding="utf-8")
        for wort in ("/ho" + "me/", "/me" + "dia/", "@gm" + "ail", "sied" + "ler", "raffi" + "nerie",
                     "stell" + "werk", "brunnen" + "trog", "dor" + "f_"):
            assert wort not in text.lower(), (rel, wort)
