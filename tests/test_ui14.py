"""UI14: Schriftgröße / Zoom der ganzen Oberfläche (app/zoom.py), Standard nach Bildschirm, lesbarerer Chat.

Nur neutrale Demodaten (Temp-Werkstatt)."""

from __future__ import annotations

import json
import os

from tests.test_gui import fenster, warte, ws  # noqa: F401


# ---------------------------------------------------------------- reine Logik
def test_auto_prozent_nach_bildschirm():
    from app import zoom
    assert zoom.auto_prozent(1184, 800) == 100            # kleiner Bildschirm: nichts vergrößern
    assert zoom.auto_prozent(1366, 728) == 100
    assert zoom.auto_prozent(1920, 1040) == 110
    assert zoom.auto_prozent(2560, 1368) == 125           # großer Monitor: größer (150 % war zu groß)
    assert zoom.auto_prozent(2560, 1368) > zoom.auto_prozent(1920, 1040)
    assert zoom.auto_prozent(3840, 2100) >= 150
    # nach dem Zoom bleibt immer genug Platz (mind. 1184 × 860 logische Pixel)
    for b, h in ((1184, 800), (1600, 900), (1920, 1040), (2560, 1080), (2560, 1368), (3840, 2100), (5120, 2800)):
        p = zoom.auto_prozent(b, h)
        assert p == 100 or (b * 100 / p >= 1184 and h * 100 / p >= 860), (b, h, p)
    assert zoom.auto_prozent(1920, 1200, dpi=160) > zoom.auto_prozent(1920, 1200)   # dichter Bildschirm: eine Stufe mehr


def test_stufen_und_schritte():
    from app import zoom
    assert zoom.STUFEN[0] == 90 and zoom.STUFEN[-1] == 200 and 100 in zoom.STUFEN
    assert zoom.schritt_von(100, 1) == 110 and zoom.schritt_von(100, -1) == 90
    assert zoom.schritt_von(200, 1) == 200 and zoom.schritt_von(90, -1) == 90
    assert zoom.naechste_stufe(128) == 125


def test_speichern_in_oberflaeche_json(werkstatt_tmp):
    from app import zoom
    assert zoom.einstellung() == zoom.AUTO
    assert zoom.setzen(140) == 140
    d = json.loads((werkstatt_tmp / "oberflaeche.json").read_text(encoding="utf-8"))
    assert d["zoom"] == 140
    assert zoom.schritt(1) == 150 and zoom.schritt(-1) == 140
    zoom.schritt(0)                                       # Strg+0: zurück auf automatisch
    assert zoom.einstellung() == zoom.AUTO


def test_vor_qapplication_setzt_scale_factor(werkstatt_tmp, monkeypatch):
    from app import zoom
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")    # misst nicht extern
    monkeypatch.delenv("QT_SCALE_FACTOR", raising=False)
    monkeypatch.delenv("KNETOMATI_QT_SCALE_BASIS", raising=False)
    (werkstatt_tmp / "oberflaeche.json").write_text(json.dumps({"zoom_bildschirm": {"breite": 2560, "hoehe": 1368, "dpi": 109}}))
    alt = zoom._angewandt
    try:
        assert zoom.vor_qapplication() == 125
        assert os.environ["QT_SCALE_FACTOR"] == "1.25"
        zoom.setzen(125)
        assert zoom.vor_qapplication() == 125             # Basis wird nicht doppelt multipliziert
        assert os.environ["QT_SCALE_FACTOR"] == "1.25"
        assert zoom.schrift_faktor() == 1.0
        zoom.setzen(150)
        assert abs(zoom.schrift_faktor() - 1.2) < 1e-6 and "Neustart" in zoom.text_status()
    finally:
        zoom._angewandt = alt


def test_qss_schrift_faktor():
    import re
    from app import theme
    normal, gross = theme.qss(), theme.qss(1.5)
    a = [int(x) for x in re.findall(r"font-size:\s*(\d+)px", normal)]
    b = [int(x) for x in re.findall(r"font-size:\s*(\d+)px", gross)]
    assert a and len(a) == len(b) and all(y == round(x * 1.5) for x, y in zip(a, b))
    assert "font-size: 21px" in gross                     # Grundschrift 14 px → 21 px


def test_keine_privaten_namen_im_code():
    import re
    from pathlib import Path
    for datei in ("app/zoom.py", "tests/test_ui14.py"):
        text = (Path(__file__).resolve().parent.parent / datei).read_text(encoding="utf-8")
        for verboten in ("/" + "home/", "/" + "media/"):
            assert verboten not in text
        assert not re.search(r"[\w.]+@[\w-]+\.\w+", text)


# ---------------------------------------------------------------- Oberfläche
def test_chat_lesbar_und_legende():
    from app.theme import GROESSE
    from app.ui import chat
    assert chat.chat_schrift_px(False) >= 16 and chat.chat_schrift_px(False) > GROESSE["basis"]
    assert chat.BILD_KANTE_SEITE >= 300
    assert 600 <= chat.lesebreite() <= 1100               # etwa 70–90 Zeichen
    from PySide6.QtWidgets import QLabel
    leg = chat.chat_legende()
    texte = [leg.findChild(QLabel, f"chat_legende_{i}").text() for i in range(3)]
    assert "KI" in texte[0] and "Programm" in texte[1] and "Du" in texte[2]


def test_einstellungen_oberflaeche_und_kuerzel(fenster):
    from PySide6.QtWidgets import QComboBox, QPushButton
    from app import zoom
    f = fenster
    f.zeige("einstellungen")
    seite = f.seiten["einstellungen"]
    seite.reiter_knoepfe["oberflaeche"].click()
    warte(sek=0.2)
    wahl = seite.findChild(QComboBox, "zoom_wahl")
    assert wahl is not None and wahl.isVisible() and wahl.itemData(0) == zoom.AUTO
    f.zoom_schritt(1)                                     # wie Strg+Plus
    assert zoom.einstellung() == zoom.schritt_von(zoom.auto_wert(), 1) == wahl.currentData()
    assert seite.findChild(QPushButton, "zoom_neustart").isVisible()
    f.zoom_schritt(0)                                     # Strg+0
    assert zoom.einstellung() == zoom.AUTO and wahl.currentIndex() == 0
    assert not seite.findChild(QPushButton, "zoom_neustart").isVisible()


def test_kleiner_bildschirm_nichts_abgeschnitten(fenster):
    """1184 px Breite: kein sichtbarer Knopf ragt seitlich aus dem Fenster (senkrecht darf gescrollt werden)."""
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QPushButton
    f = fenster
    f.resize(1184, 800)
    for seite in ("chat", "einstellungen", "auftraege"):
        f.zeige(seite)
        warte(sek=0.4)
        for b in f.findChildren(QPushButton):
            if b.isVisible() and b.width() > 0 and b.window() is f:
                r = QRect(b.mapTo(f, QPoint(0, 0)), b.size())
                assert r.left() >= 0 and r.right() < f.width(), (seite, b.objectName(), b.text(), r)
