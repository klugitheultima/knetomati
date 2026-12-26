"""EG4/EGK1: Nach dem Begehen (Ego-Kamera) ist die Orbit-Kamera genau wie vorher – auch wenn vor dem Einstieg noch
Dreh-Schwung (Damping) lief; der fror sonst ein und drehte die Kamera nach dem Ausstieg weiter, bei Schwung nach oben
bis in die Draufsicht. Drehen, Zoomen und Verschieben gehen sofort wieder; ein kurzer Hinweis erklärt die Maus, W A S D
schiebt (KW1) auch ohne Begehen die Ansicht – der Hinweis nennt das. Passt die gemerkte Kamera nicht mehr zum Modell, wird eingepasst.
Offscreen, nur synthetische Demodaten."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from tests.test_gui import fenster, warte, ws  # noqa: F401
from tests.test_ui13 import _js, _laden


def _kasten(lo, hi):
    def bau(pfad: Path):
        from tests.test_grundriss import _Haus
        b = _Haus()
        b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "Kasten", "mesh": 0}],
                           "meshes": [b.kasten(lo, hi)]})
        return Path(pfad)
    return bau


_trog = _kasten((-1.2, 0, -0.6), (1.2, 1.4, 0.6))


def _maus(a3, art, pos, knopf):
    w = a3._ansicht.focusProxy()
    t = {"down": QEvent.MouseButtonPress, "move": QEvent.MouseMove, "up": QEvent.MouseButtonRelease}[art]
    ev = QMouseEvent(t, QPointF(pos), QPointF(w.mapToGlobal(pos)), knopf if art != "move" else Qt.NoButton,
                     knopf if art != "up" else Qt.NoButton, Qt.NoModifier)
    QApplication.sendEvent(w, ev)


def _ziehen(a3, knopf=Qt.LeftButton, dx=120, dy=0, schritte=6, pause=0.03):
    """Echtes Ziehen über Qt-Mausereignisse (Chromium vergibt die Zeiger-ID, Pointer-Capture greift wie im Alltag)."""
    w = a3._ansicht.focusProxy()
    m = QPoint(w.width() // 2, w.height() // 2)
    _maus(a3, "move", m, knopf)
    _maus(a3, "down", m, knopf)
    warte(sek=0.03)
    for i in range(1, schritte + 1):
        _maus(a3, "move", m + QPoint(dx * i // schritte, dy * i // schritte), knopf)
        warte(sek=pause)
    _maus(a3, "up", m + QPoint(dx, dy), knopf)


def _info(a3):
    return _js(a3, "JSON.stringify(viewer.orbitInfo())")


def _gleich(a, b, tol=1e-6):
    for k in ("pos", "ziel", "up"):
        assert a[k] == pytest.approx(b[k], abs=tol), (k, a[k], b[k])
    for k in ("near", "far", "zoom"):
        assert a[k] == pytest.approx(b[k], rel=1e-9), (k, a[k], b[k])


def _ruhig(a3):
    assert warte(lambda: _info(a3)["rest"] < 1e-4, 30)          # Schwung abgeklungen (unter Last wenige Bilder/s)


def _esc(a3):
    _js(a3, "window.dispatchEvent(new KeyboardEvent('keydown', {code: 'Escape', key: 'Escape'})); 1")


@pytest.mark.parametrize("weg", ["knopf", "kreuz", "esc"])
def test_nach_dem_begehen_ist_die_kamera_genau_wie_vorher(fenster, ws, weg):
    """Schwung nach oben (wie ein schneller Zug kurz vor dem Klick auf „Begehen“), dann laufen und umsehen, dann aus:
    Kamera exakt wie beim Einstieg, kein Weiterdrehen in die Draufsicht, Steuerung frei, kein hängender Zeiger."""
    s, a3, _ = _laden(fenster, _trog, "Trog")
    _ruhig(a3)
    _ziehen(a3, Qt.LeftButton, 0, 90, schritte=3, pause=0.01)        # kurzer Zug nach unten = Kamera nach oben
    vor = _js(a3, "(() => { const v = viewer.orbitInfo(); viewer.egoStart(); return JSON.stringify(v); })()")
    assert vor["rest"] > 1e-3, "kein Schwung erzeugt – Test prüft dann nichts"
    s._ego_anzeigen(True)                                            # UI wie nach dem Knopf (der Viewer läuft schon)
    e = _info(a3)
    assert e["ego"] and not e["enabled"] and e["near"] == pytest.approx(0.03)
    _ziehen(a3, Qt.RightButton, 80, 40)                              # umsehen
    _js(a3, "viewer.egoTaste('KeyW', true); viewer.egoSchritt(0.6); viewer.egoTaste('KeyW', false); 1")
    if weg == "knopf":
        s.b_ego.click()
    elif weg == "kreuz":
        s.b_ego_aus.click()
    else:
        _esc(a3)
    assert warte(lambda: not s.ego_aktiv(), 3)
    nach = _info(a3)
    assert not nach["ego"] and nach["enabled"] and nach["state"] == -1 and nach["zeiger"] == 0
    assert nach["rest"] == 0 and not nach["flug"]
    _gleich(nach, vor)
    warte(sek=0.6)                                                   # dreht nichts nach
    _gleich(_info(a3), vor)
    # Drehen (links und rechts), Verschieben (Mitte), Zoomen (Rad) gehen sofort
    _ziehen(a3, Qt.LeftButton, 120, 0)
    _ruhig(a3)
    d = _info(a3)
    assert d["pos"] != pytest.approx(vor["pos"], abs=1e-2) and d["ziel"] == pytest.approx(vor["ziel"], abs=1e-6)
    _ziehen(a3, Qt.RightButton, 120, 0)
    _ruhig(a3)
    r = _info(a3)
    assert r["pos"] != pytest.approx(d["pos"], abs=1e-2) and r["ziel"] == pytest.approx(vor["ziel"], abs=1e-6)
    _ziehen(a3, Qt.MiddleButton, 120, 0)
    _ruhig(a3)
    m = _info(a3)
    assert m["ziel"] != pytest.approx(r["ziel"], abs=1e-2)
    abstand = lambda i: sum((a - b) ** 2 for a, b in zip(i["pos"], i["ziel"])) ** 0.5   # noqa: E731
    _js(a3, "document.querySelector('canvas').dispatchEvent(new WheelEvent('wheel', {deltaY: 300, bubbles: true, "
            "cancelable: true, clientX: 300, clientY: 300})); 1")
    _ruhig(a3)
    assert abstand(_info(a3)) > abstand(m) * 1.05


def test_rechte_taste_verschiebt_nach_dem_begehen_wenn_eingestellt(fenster, ws):
    s, a3, _ = _laden(fenster, _trog, "Trog")
    _js(a3, "viewer.rechteTaste('verschieben'); 1")
    s.b_ego.click()
    assert _info(a3)["ego"]
    s.b_ego.click()
    vor = _info(a3)
    assert vor["enabled"] and vor["rechts"] == 2                     # THREE.MOUSE.PAN
    _ziehen(a3, Qt.RightButton, 120, 0)
    _ruhig(a3)
    assert _info(a3)["ziel"] != pytest.approx(vor["ziel"], abs=1e-2)
    t = _js(a3, "JSON.stringify(viewer.egoTipp())")
    assert "rechte Taste" in t["text"]


def test_hinweis_nach_dem_begehen_und_bei_wasd(fenster, ws):
    """Nach dem Ausstieg: kurzer, verständlicher Hinweis (drehen, zoomen, verschieben, W A S D schieben);
    Klick ins Bild blendet ihn aus. W A S D ohne Begehen schiebt die Ansicht (KW1) statt eines Hinweises."""
    s, a3, _ = _laden(fenster, _trog, "Trog")
    assert not _js(a3, "JSON.stringify(viewer.egoTipp())")["sichtbar"]
    s.b_ego.click()
    assert not _js(a3, "JSON.stringify(viewer.egoTipp())")["sichtbar"]
    _esc(a3)
    assert warte(lambda: not s.ego_aktiv(), 3)
    t = _js(a3, "JSON.stringify(viewer.egoTipp())")
    assert t["sichtbar"] and t["art"] == "zurueck"
    for wort in ("normalen Ansicht", "ziehen = drehen", "Mausrad = zoomen", "Mausrad gedrückt ziehen = verschieben",
                 "W A S D = Ansicht schieben"):
        assert wort in t["text"], wort
    _ziehen(a3, Qt.LeftButton, 30, 0)
    assert not _js(a3, "JSON.stringify(viewer.egoTipp())")["sichtbar"]
    _js(a3, "window.dispatchEvent(new KeyboardEvent('keydown', {code: 'KeyW', key: 'w'})); "
            "window.dispatchEvent(new KeyboardEvent('keyup', {code: 'KeyW', key: 'w'})); 1")
    t = _js(a3, "JSON.stringify(viewer.egoTipp())")
    assert not t["sichtbar"]                                         # kein „nur beim Begehen“ mehr
    # beim nächsten Begehen verschwindet er
    s.b_ego.click()
    assert not _js(a3, "JSON.stringify(viewer.egoTipp())")["sichtbar"]
    s.b_ego.click()


def test_wuerfel_beendet_das_begehen_und_fliegt_sauber(fenster, ws):
    s, a3, _ = _laden(fenster, _trog, "Trog")
    s.b_ego.click()
    _js(a3, "viewer.ansicht('vorne'); 1")
    assert warte(lambda: not s.ego_aktiv(), 3)
    assert warte(lambda: not _info(a3)["flug"], 3)
    i = _info(a3)
    assert i["enabled"] and i["up"] == [0, 1, 0] and i["near"] < 0.03
    assert i["pos"][0] == pytest.approx(i["ziel"][0], abs=1e-3) and i["pos"][2] < i["ziel"][2]      # vorne = −Z
    _ziehen(a3, Qt.LeftButton, 120, 0)
    _ruhig(a3)
    assert _info(a3)["pos"] != pytest.approx(i["pos"], abs=1e-2)


def test_veraltete_kamera_nach_modellwechsel_wird_eingepasst(fenster, ws):
    """Wird beim Begehen ein ganz anderes Modell geladen (weit weg, z. B. andere Version), passt die gemerkte Kamera
    nicht mehr: Beim Ausstieg wird das neue Modell eingepasst statt ins Leere zu schauen."""
    s, a3, _ = _laden(fenster, _trog, "Trog")
    s.b_ego.click()
    g = []
    a3.geladen.connect(g.append)
    vd = fenster.kontext.version_dir()
    weit = vd.parent / "weit.glb"
    _kasten((300, 0, 300), (302, 2, 302))(weit)
    a3.laden(weit)
    assert warte(lambda: g, 15)
    warte(sek=0.3)
    assert _info(a3)["ego"]
    s.b_ego_aus.click()
    i = _info(a3)
    assert i["enabled"] and not i["ego"]
    assert i["ziel"] == pytest.approx([301, 1, 301], abs=0.05)
    assert 1 < sum((a - b) ** 2 for a, b in zip(i["pos"], i["ziel"])) ** 0.5 < 20


def test_neue_dateien_ohne_private_namen():
    wurzel = Path(__file__).resolve().parent.parent
    for rel in ("app/ansicht3d/web/ego.js", "app/ansicht3d/web/viewer.js", "app/ansicht3d/web/index.html",
                "tests/test_egk1.py"):
        text = (wurzel / rel).read_text(encoding="utf-8")
        for wort in ("/ho" + "me/", "/me" + "dia/", "@gm" + "ail", "20" + "84", "sied" + "ler", "raffi" + "nerie",
                     "stell" + "werk", "brunnen" + "trog", "dor" + "f_"):
            assert wort not in text.lower(), (rel, wort)
