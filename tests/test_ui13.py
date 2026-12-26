"""UI13: Clip-Leiste unter der 3D-Bühne, schmale modellbezogene Chat-Leiste, „Begehen (Ego)“ mit Hinweis und
„Dach ausblenden“, Prüfliste der Wünsche zu früheren Versionen (3D-Ansicht und „Entscheiden“).
Offscreen, nur neutrale Demodaten."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from tests.test_gui import _auswahl, _zweites_modell, fenster, png, warte, ws  # noqa: F401


def _chat():
    from core.dienste import chat
    return chat


# ---------------------------------------------------------------------------------------------- Chat-Leiste
def test_chat_leiste_schmal_ziehgriff_breite_und_zustand_gemerkt(fenster, ws):
    from app import merker
    from app.hauptfenster import MIN_BREITE
    from app.ui.chat import LEISTE_BREITE, LEISTE_MAX, LEISTE_MIN, LEISTE_ZU, ChatLeiste
    assert 280 <= LEISTE_BREITE <= 320 and LEISTE_MIN < LEISTE_BREITE < LEISTE_MAX
    _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    fenster.resize(MIN_BREITE, 800)
    leiste, stapel = fenster.chat_leiste, fenster.stapel
    leiste.oeffnen(True)
    warte(sek=0.3)
    assert fenster.width() <= MIN_BREITE + 2                              # Mindestbreite bleibt
    assert leiste.inhalt.width() == LEISTE_BREITE
    assert leiste.geometry().left() >= stapel.geometry().right()          # neben der Seite, überdeckt nichts
    assert leiste.geometry().bottom() < fenster.fuss.geometry().top() + 1
    # Ziehgriff: nach links ziehen = breiter (begrenzt), beim Loslassen gemerkt
    g = leiste.griff
    mitte = g.rect().center()
    QTest.mousePress(g, Qt.LeftButton, pos=mitte)
    QTest.mouseMove(g, mitte - QPoint(80, 0))
    QTest.mouseRelease(g, Qt.LeftButton, pos=mitte - QPoint(80, 0))
    warte(sek=0.2)
    assert leiste.breite == LEISTE_BREITE + 80 and merker.wert("chat_leiste_breite") == LEISTE_BREITE + 80
    leiste.breite_setzen(5000)
    assert leiste.breite == LEISTE_MAX
    leiste.breite_setzen(10, merken=True)
    assert leiste.breite == LEISTE_MIN and merker.wert("chat_leiste_breite") == LEISTE_MIN
    assert fenster.width() <= MIN_BREITE + 2
    # Einklappen: schmaler Rand, gemerkt; eine neue Leiste übernimmt Breite und Zustand
    leiste.b_zu.click()
    assert not leiste.ist_offen() and leiste.width() == LEISTE_ZU and merker.wert("chat_leiste_offen") is False
    neu = ChatLeiste(fenster, fenster.kontext)
    assert not neu.ist_offen() and neu.breite == LEISTE_MIN
    neu.deleteLater()


def test_chat_leiste_zeigt_nur_das_gezeigte_modell(fenster, ws):
    chat = _chat()
    pid, b, m, n, vd = _auswahl(fenster, ws)
    m2, n2, _vd2 = _zweites_modell(ws, pid, b)
    chat.schreiben(pid, "timo", "Griff dicker", name="Timo", bezug={"bereich": b, "modell": m, "version": n}, art="wunsch")
    chat.schreiben(pid, "ki", "Mach ich", name="Modellbau-KI", bezug={"bereich": b, "modell": m})
    chat.schreiben(pid, "ki", "Anderes Modell fertig", name="Modellbau-KI", bezug={"bereich": b, "modell": m2})
    chat.schreiben(pid, "ki", "Projekt allgemein")
    chat.schreiben(None, "spiel", "Ganz allgemein")
    fenster.zeige("ansicht")
    leiste = fenster.chat_leiste
    leiste.oeffnen(True)
    fenster.chat_pruefen()
    warte(sek=0.3)
    texte = [bl.m["text"] for bl in leiste.panel.verlauf.blasen]
    assert texte == ["Griff dicker", "Mach ich"]                           # nur dieses Modell, mit Wunsch
    assert not hasattr(leiste, "filter")                                  # kein „Alle“ mehr in der Leiste
    # Zähler am eingeklappten Rand: nur Ungelesenes zum Modell
    leiste.oeffnen(False)
    chat.schreiben(pid, "ki", "Noch eine Frage zum Griff", name="Modellbau-KI", bezug={"bereich": b, "modell": m})
    chat.schreiben(pid, "ki", "Zum anderen", name="Modellbau-KI", bezug={"bereich": b, "modell": m2})
    fenster.chat_pruefen()
    warte(sek=0.2)
    assert leiste.streifen.zahl == 1
    # ohne Modell: nur ein Hinweis, keine fremden Nachrichten
    fenster.kontext.waehle(b, None, None)
    leiste.oeffnen(True)
    warte(sek=0.2)
    assert leiste.panel.verlauf.blasen == [] and leiste.panel.modus == "keins"
    assert not leiste.panel.eingabe.isEnabled()
    # ↗ führt zum ganzen Chat (Seite „Chat“, auf das Modell gefiltert)
    fenster.kontext.waehle(b, m, n)
    leiste.ziel_pruefen(erzwingen=True)
    leiste.b_alle.click()
    assert fenster.aktuelle_ansicht() == "chat"
    s = fenster.seiten["chat"]
    assert s.modellwahl.currentData() == (b, m)


def test_lange_nachricht_in_der_leiste_gekuerzt_und_umbrechbar(fenster, ws):
    from app.ui.chat import KOMPAKT_ZEICHEN, umbrechbar
    chat = _chat()
    pid, b, m, n, vd = _auswahl(fenster, ws)
    lang = "Bericht: " + " ".join(["Knoten_mit_sehr_langem_Namen_ohne_Leerzeichen"] * 20)
    chat.schreiben(pid, "ki", lang, name="Ein sehr langer Absendername für eine Sitzung", bezug={"bereich": b, "modell": m})
    fenster.zeige("ansicht")
    leiste = fenster.chat_leiste
    leiste.oeffnen(True)
    fenster.chat_pruefen()
    warte(sek=0.3)
    bl = leiste.panel.verlauf.blasen[-1]
    assert bl.m["text"] == lang and bl.b_mehr is not None
    assert len(bl.text.text().replace("​", "")) <= KOMPAKT_ZEICHEN + 2
    bl.b_mehr.click()
    assert bl.text.text().replace("​", "") == lang
    v = leiste.panel.verlauf
    assert v.widget().minimumSizeHint().width() <= v.viewport().width() + 1   # nichts ragt rechts heraus
    assert umbrechbar("kurz") == "kurz" and "​" in umbrechbar("a_b_c_d_e_f_g_h_i_j_k")


# ---------------------------------------------------------------------------------------------- Clip-Leiste
def _js(a3, code):
    r = []
    a3.js_wert(code, r.append)
    warte(lambda: r, 5)
    return json.loads(r[0]) if r and isinstance(r[0], str) else (r[0] if r else None)


def _quat_winkel(q, ziel):
    d = abs(sum(a * b for a, b in zip(q, ziel)))
    return math.degrees(2 * math.acos(min(1.0, d)))


def _laden(fenster, glb_bau, name="Klappwand"):
    from core.dienste import projekte, versionen
    p = projekte.anlegen("Demo", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Teile")
    m = projekte.modell_anlegen(p, b, name)
    n, vd = projekte.neue_version(p, b, m)
    glb_bau(vd / "modell.glb")
    versionen.manifest_schreiben(vd, {"quelle": "skript", "status": "abnahme"})
    k = fenster.kontext
    fenster.aktualisiere_projektliste()
    k.setze_projekt(p)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    a3 = s.ansicht
    assert warte(lambda: a3.hat_webgl() is not None, 15)
    if not a3.hat_webgl():
        pytest.skip("WebGL nicht verfügbar")
    geladen = []
    a3.geladen.connect(geladen.append)
    s.neu()
    assert warte(lambda: geladen, 15)
    warte(sek=0.3)
    return s, a3, (p, b, m, n, vd)


def test_clipleiste_unter_der_buehne_spielt_clips_wie_der_pruefstand(fenster, ws):
    from tests import demo_glb
    fenster.resize(1184, 820)
    s, a3, _ = _laden(fenster, demo_glb.klappwand)
    cl = s.clipleiste
    # sofort sichtbar, direkt unter der Bühne, nicht in der Werkzeugleiste
    assert cl.isVisible() and s.zustand_leiste.isVisible()
    unten = s.stapel_3d.mapTo(s, s.stapel_3d.rect().bottomLeft()).y()
    assert cl.mapTo(s, cl.rect().topLeft()).y() >= unten - 1
    assert not s.werkzeugleiste.isAncestorOf(cl)
    assert [e["name"] for e in cl.eintraege] == ["ausfahren", "ausgefahren", "eingeklappt", "einklappen", "wackeln", "Antrieb"]
    assert cl.b_play.isVisible() and cl.regler.isVisible() and cl.b_schleife.isVisible() and cl.wahl.isVisible()

    def fluegel():
        return _js(a3, "JSON.stringify(viewer.zustandProbe('Fluegel_L'))")["quat"]
    zu = demo_glb._quat((0, 1, 0), -90)
    assert _quat_winkel(fluegel(), zu) < 1
    # einmal abspielen (Schleife aus): danach steht das Modell im Zustand, in dem der Clip endet
    assert not cl.schleife()
    cl.spielen("ausfahren", neu=True)
    assert cl.laeuft() and cl.b_play.text() == "❚❚"
    assert s.zustand()["name"] == "Ausgefahren"                          # Chip zeigt gleich das Ziel
    assert warte(lambda: not cl.laeuft(), 6)
    warte(sek=0.3)
    assert _quat_winkel(fluegel(), [0, 0, 0, 1]) < 1
    assert _js(a3, "JSON.stringify(viewer.clipInfo())")["name"] == ""   # Clip beendet, Zustand hält die Stellung
    assert cl.regler.value() == 1000
    # Schleife: läuft weiter; Pause hält an derselben Stelle, ▶ macht dort weiter
    cl.b_schleife.click()
    cl.spielen("wackeln", neu=True)
    warte(sek=0.8)
    st = _js(a3, "JSON.stringify(viewer.clipInfo())")
    assert st["name"] == "wackeln" and st["laeuft"] and st["schleife"]
    cl.pause()
    warte(sek=0.3)
    t1 = cl.stand()["zeit"]
    warte(sek=0.4)
    assert cl.stand()["zeit"] == pytest.approx(t1) and not cl.laeuft()
    cl.regler.sliderMoved.emit(600)                                      # (Clips der Demo dauern 0,5 s) → 0,3 s
    warte(sek=0.3)
    assert _js(a3, "JSON.stringify(viewer.clipInfo())")["zeit"] == pytest.approx(0.3, abs=0.02)
    cl.spielen()
    warte(sek=0.06)
    z = _js(a3, "JSON.stringify(viewer.clipInfo())")["zeit"]
    assert cl.laeuft() and 0.29 <= z < 0.48                              # weiter an derselben Stelle, nicht von vorn
    # Regler: springt an die Stelle (angehalten)
    cl.pause()
    cl.waehle("ausfahren")
    cl.regler.sliderMoved.emit(500)
    warte(sek=0.4)
    st = _js(a3, "JSON.stringify(viewer.clipInfo())")
    assert st["name"] == "ausfahren" and st["zeit"] == pytest.approx(0.25, abs=0.02) and not st["laeuft"]
    # Prüfstand: dieselben Clips, derselbe Stand – Zustände ruhen, der Spieler bleibt
    s.pruefstand_starten()
    warte(sek=0.3)
    assert not s.zustand_leiste.isEnabled() and cl.spieler.isEnabled()
    cl.spielen("einklappen", neu=True)
    assert warte(lambda: s.bewegung.clip_jetzt.get("name") == "einklappen", 3)
    s.schublade.schliessen()
    assert s.zustand_leiste.isEnabled()


def test_clipleiste_gelenk_zustand_ohne_clip(fenster, ws):
    from tests.demo_glb import _Bau

    def klappe(pfad):
        b = _Bau()
        b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [0]}],
                           "nodes": [{"name": "Kasten", "mesh": 0, "children": [1]},
                                     {"name": "Klappe", "mesh": 1, "extras": {"knetomati": {"beweglich": {
                                         "art": "scharnier", "achse": [1, 0, 0], "punkt": [0, 1, 0], "grenzen": [0, 90]}}}}],
                           "meshes": [b.kasten((-0.5, 0, -0.5), (0.5, 1, 0.5)), b.kasten((-0.5, 1, -0.5), (0.5, 1.05, 0.5))]})
    s, a3, _ = _laden(fenster, klappe, "Kiste")
    cl = s.clipleiste
    assert cl.isVisible() and [e["art"] for e in cl.eintraege] == ["gelenke"]
    assert cl.eintraege[0]["name"].startswith("Ruhe → ")
    cl.regler.sliderMoved.emit(500)                                        # halb auf
    warte(sek=0.3)
    q = _js(a3, "JSON.stringify(viewer.zustandProbe('Klappe'))")["quat"]
    assert _quat_winkel(q, [0, 0, 0, 1]) == pytest.approx(45, abs=2)
    cl.spielen(neu=True)
    assert warte(lambda: not cl.laeuft(), 5)
    assert s.zustand()["id"] == cl.eintraege[0]["zustand"]["id"]          # danach im Zustand „offen“
    q = _js(a3, "JSON.stringify(viewer.zustandProbe('Klappe'))")["quat"]
    assert _quat_winkel(q, [0, 0, 0, 1]) == pytest.approx(90, abs=2)


def test_modell_ohne_bewegung_zeigt_keine_clipleiste(fenster, ws):
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.neu()
    warte(sek=0.3)
    assert s.clipleiste.isHidden()


# ---------------------------------------------------------------------------------------------- Begehen (Ego)
def test_begehen_knopf_hinweis_und_dach(fenster, ws):
    from tests.test_grundriss import haus
    fenster.resize(1184, 820)
    s, a3, _ = _laden(fenster, haus, "Haus")
    assert "Begehen" in s.b_ego.text() and "👁" not in s.b_ego.text() and "👁" in s.b_optionen.text()
    assert s.b_ego.isVisible() and s.b_ego.visibleRegion().boundingRect().width() == s.b_ego.width()   # nicht abgeschnitten
    assert s.ego_hinweis.isHidden()
    s.b_ego.click()
    assert s.ego_aktiv() and s.ego_hinweis.isVisible()
    t = s.ego_text.text()
    for wort in ("W A S D", "Pfeile", "Umschalt", "Maus ziehen", "Esc", "ins Bild klicken"):
        assert wort in t
    assert s.s_dach.isVisible()                                            # das Haus hat einen Knoten „Roof“
    s.s_dach.click()
    warte(sek=0.2)
    assert _js(a3, "JSON.stringify(viewer.dachInfo())")["namen"] == ["Roof"]
    s.b_ego_aus.click()
    warte(sek=0.2)
    assert not s.ego_aktiv() and s.ego_hinweis.isHidden() and not s.s_dach.isChecked()
    assert _js(a3, "JSON.stringify(viewer.dachInfo())")["aus"] == 0       # Dach wieder da


def test_dach_knoten_erkennung(tmp_path):
    from core.dienste import glb
    from tests.demo_glb import _Bau
    b = _Bau()
    namen = ["Body", "Roof", "Roof_1", "roof.001", "Roofline", "Dach"]
    b.schreiben(tmp_path / "x.glb", {"scene": 0, "scenes": [{"nodes": list(range(len(namen)))}],
                                     "nodes": [{"name": nm, "mesh": 0} for nm in namen], "meshes": [b.kasten((0, 0, 0), (1, 1, 1))]})
    assert glb.dach_knoten(tmp_path / "x.glb") == ["Roof", "Roof_1", "roof.001"]
    assert glb.dach_knoten(tmp_path / "fehlt.glb") == []


# ---------------------------------------------------------------------------------------------- Prüfliste
def _vorversion_mit_wuenschen(fenster, ws):
    """v1 mit zwei Markierungen (eine davon von der KI abgehakt) und „KI beauftragen“-Anmerkung, v2 wartet."""
    from app.ui import entscheidung
    from core.dienste import projekte, versionen
    chat = _chat()
    pid, b, m, n, vd = _auswahl(fenster, ws)
    m1 = versionen.markierung_hinzu(vd, "Griff dicker", [0, 0.5, 0], {"pos": [2, 1, 2], "ziel": [0, 0.5, 0]}, arten=["form"])
    m2 = versionen.markierung_hinzu(vd, "Klinge matter", [0.3, 0.8, 0], {"pos": [-2, 1, 2], "ziel": [0, 0.8, 0]}, arten=["oberflaeche"])
    (vd / entscheidung.WUNSCHBILDER).mkdir()
    png(vd / entscheidung.WUNSCHBILDER / f"m{m1['nr']}.png", "#3080c0")
    # so schreibt „KI beauftragen“ den Wunschtext in die Anmerkung (Markierungen + freier Teil)
    versionen.manifest_aendern(vd, status="zurueck", anmerkung=f"1) [Form / 3D] Griff dicker; 2) [Oberfläche & Farbe] Klinge matter; Stiel länger")
    w = chat.schreiben(pid, "timo", "Griff dicker", name="Timo", bezug={"bereich": b, "modell": m, "version": n, "markierung": m1["nr"]},
                       art="wunsch")
    chat.schreiben(pid, "ki", "Griff ist jetzt 4 mm dicker", name="Modellbau-KI", antwort_auf=[w["id"]], bezug={"bereich": b, "modell": m})
    versionen.markierung_erledigt(vd, m2["nr"], True, notiz="Klinge hat jetzt Rauheit 0,7")
    n2, vd2 = projekte.neue_version(pid, b, m)
    from tests.test_gui import glb_wuerfel
    glb_wuerfel(vd2 / "modell.glb")
    versionen.manifest_schreiben(vd2, {"modell": m, "version": n2, "quelle": "ki", "dreiecke": 12, "masse_m": [1, 1, 1],
                                       "materialien": [], "parameter": {}, "lizenz": {"art": "eigen", "hinweise": []}, "status": "abnahme"})
    chat.schreiben(pid, "system", f"🔍 Liegt zur Abnahme – Axt\nv{n2} zur Abnahme: Stiel 10 cm länger", status="abnahme",
                   bezug={"bereich": b, "modell": m, "version": n2}, art="status")
    fenster.kontext.aktualisieren()
    fenster.kontext.waehle(b, m, n2)
    return pid, b, m, n, vd, n2, vd2, m1, m2


def test_pruefliste_daten_antworten_und_abhaken(fenster, ws):
    from app.ui import entscheidung
    from core.dienste import versionen
    pid, b, m, n, vd, n2, vd2, m1, m2 = _vorversion_mit_wuenschen(fenster, ws)
    md = vd.parent.parent
    liste = entscheidung.pruefliste(md, n2, pid)
    assert [(e["version"], e["nr"], e["text"]) for e in liste] == [(n, m1["nr"], "Griff dicker"), (n, m2["nr"], "Klinge matter"),
                                                                    (n, None, "Stiel länger")]
    e1, e2, e3 = liste
    assert e1["status"] == "offen" and e1["antwort"] == "Griff ist jetzt 4 mm dicker" and e1["antwort_quelle"] == "chat"
    assert e1["bild"] is not None and e1["kamera"]["pos"] == [2, 1, 2] and e1["arten"] == ["form"]
    assert e2["status"] == "umgesetzt" and e2["antwort"] == "Klinge hat jetzt Rauheit 0,7" and e2["antwort_quelle"] == "notiz"
    assert e3["antwort_quelle"] == "verlauf" and "Stiel 10 cm länger" in e3["antwort"]
    assert entscheidung.pruef_zahlen(liste) == {"offen": 2, "umgesetzt": 1, "geprueft": 0}
    # die Anmerkung zählt nicht mehr doppelt (vorher: Markierung + derselbe Text in der Anmerkung)
    assert [t for _n, t in entscheidung.offene_anmerkungen(md)] == ["1) [Form / 3D] Griff dicker", "Stiel länger"]
    # Abhaken (nur Timo): geprüft + erledigt; Zurücknehmen
    assert entscheidung.pruef_abhaken(e1, True)
    mk = versionen.markierungen_lesen(vd)[0]
    assert mk["geprueft"] is True and mk["erledigt"] is True
    assert entscheidung.pruef_abhaken(e3, True)
    assert versionen.manifest_lesen(vd)["anmerkung_geprueft"] is True and entscheidung.offene_anmerkungen(md) == []
    liste = entscheidung.pruefliste(md, n2, pid)
    assert [e["status"] for e in liste] == ["geprueft", "umgesetzt", "geprueft"]
    assert entscheidung.pruef_abhaken(liste[0], False)
    assert "geprueft" not in versionen.markierungen_lesen(vd)[0] and not versionen.markierungen_lesen(vd)[0]["erledigt"]
    # die gezeigte Version selbst: nur mit mit_aktueller (als „neu“)
    versionen.markierung_hinzu(vd2, "Neu an v2", [0, 0, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    assert all(e["version"] == n for e in entscheidung.pruefliste(md, n2, pid))
    neu = [e for e in entscheidung.pruefliste(md, n2, pid, mit_aktueller=True) if e["neu"]]
    assert [e["text"] for e in neu] == ["Neu an v2"]


def test_pruefliste_in_3d_springt_und_hakt_ab(fenster, ws):
    pid, b, m, n, vd, n2, vd2, m1, m2 = _vorversion_mit_wuenschen(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.neu()
    warte(sek=0.3)
    pl = s.pruefliste
    assert not pl.isHidden() and len(pl.karten) == 3
    assert "3 zu prüfen" in s.pruef_kachel.info_text()          # PL1: eigene Kachel „✔ Zu prüfen“ statt Zeile in „Deine Wünsche“
    # Klick auf einen Eintrag: Kamera der Markierung, Zielring an der Stelle
    gesprungen = []
    s.ansicht.kamera_setzen = lambda pos, ziel: gesprungen.append((pos, ziel))
    ziel = []
    s.ansicht.zielpunkt = lambda p=None: ziel.append(p)
    karte = next(k for k in pl.karten if k.e["nr"] == m1["nr"])
    QTest.mouseClick(karte, Qt.LeftButton, pos=QPoint(karte.width() - 20, karte.height() // 2))
    assert gesprungen[-1] == ([2, 1, 2], [0, 0.5, 0]) and ziel[-1] == [0, 0.5, 0]
    karte.b_haken.click()
    warte(sek=0.1)
    from core.dienste import versionen
    assert next(x for x in versionen.markierungen_lesen(vd) if x["nr"] == m1["nr"])["geprueft"] is True
    assert next(k for k in s.pruefliste.karten if k.e["nr"] == m1["nr"]).e["status"] == "geprueft"


def test_entscheiden_klick_auf_anmerkungen_klappt_liste_auf(fenster, ws):
    pid, b, m, n, vd, n2, vd2, m1, m2 = _vorversion_mit_wuenschen(fenster, ws)
    fenster.zeige("abnahme")
    warte(sek=0.3)
    ab = fenster.seiten["abnahme"]
    from app.ui.ansicht_abnahme import EntscheidKachel
    karte = next(c for c in ab.findChildren(EntscheidKachel) if c.version["modell"] == m)
    assert karte.anmerkungen is not None and "2 Anmerkungen offen" in karte.anmerkungen.text()
    pl = ab.vorschau.pruefliste
    QTest.mouseClick(karte, Qt.LeftButton, pos=karte.anmerkungen.geometry().center())
    warte(sek=0.2)
    assert ab._gewaehlt == (b, m) and not pl.isHidden() and pl.liste.isVisible()
    assert {k.e["text"] for k in pl.karten} == {"Griff dicker", "Klinge matter", "Stiel länger"}
    # Klick auf einen Eintrag öffnet die 3D-Ansicht an der Stelle
    karte2 = next(k for k in pl.karten if k.e["nr"] == m1["nr"])
    karte2.gewaehlt.emit(karte2.e)
    warte(sek=0.3)
    assert fenster.aktuelle_ansicht() == "ansicht"


def test_neue_dateien_ohne_private_pfade():
    wurzel = Path(__file__).resolve().parent.parent
    for rel in ("app/ui/clipleiste.py", "app/ui/pruefliste.py", "tests/test_ui13.py"):
        text = (wurzel / rel).read_text(encoding="utf-8")
        for wort in ("/ho" + "me/", "/me" + "dia/", "@gm" + "ail"):
            assert wort not in text, (rel, wort)


# ---------------------------------------------------------------------------------------------- Rückmeldung im Chat
def _mcp(name, **a):
    import mcp_server
    r = mcp_server.call_tool(name, a)
    assert not r.get("isError"), r
    return json.loads(r["content"][0]["text"])


def test_ki_abholung_zustellstatus_und_hoerstatus(ws):
    import os
    import threading
    from core.dienste import ki_verbindung, projekte
    chat = _chat()
    pid = projekte.anlegen("Test", "godot")["id"]
    # Hör-Status: niemand → weiß; nur verbunden ohne ki_anmelden → weiß mit Hinweis; angemeldet → gelb; wartet → grün
    st = ki_verbindung.hoer_status()
    assert st["stufe"] == "weiss" and "keine KI hört zu" in st["text"] and "Einstellungen" in st["hinweis"]
    ki_verbindung.melden(pid=os.getppid(), client="claude-code")
    st = ki_verbindung.hoer_status()
    assert st["stufe"] == "weiss" and "ki_anmelden" in st["hinweis"]
    ki_verbindung.melden(pid=os.getpid(), name="Test-KI", modellbau=True, wartet=False)
    st = ki_verbindung.hoer_status()
    assert st["stufe"] == "gelb" and st["text"].startswith("Test-KI arbeitet – zuletzt aktiv vor")
    ki_verbindung.melden(pid=os.getpid(), wartet=True)
    assert ki_verbindung.hoer_status() == {"stufe": "gruen", "text": "Test-KI hört zu",
                                           "hinweis": "Deine Nachricht wird sofort abgeholt."}
    # Zustellung: gesendet → abgeholt (chat_offen) → beantwortet (antwort_auf)
    a = chat.schreiben(pid, "timo", "Erste Bitte", name="Timo")
    b = chat.schreiben(pid, "timo", "Zweite Bitte", name="Timo")
    leer = {"bis_nr": 0, "zeit": "", "ids": {}}
    assert chat.ki_lesestand(pid) == leer
    nichts = set()
    assert chat.zustellung(a, chat.ki_lesestand(pid), nichts) == "gesendet"
    gelesen_vorher = chat.lesestand(pid)
    _mcp("chat_offen", projekt=pid)
    ki = chat.ki_lesestand(pid)
    assert a["id"] in ki["ids"] and b["id"] in ki["ids"] and ki["bis_nr"] >= b["nr"] and ki["zeit"]
    assert chat.zustellung(a, ki, chat.beantwortete_ids(pid)) == "abgeholt"
    assert chat.lesestand(pid) == gelesen_vorher                      # Timos eigener Lesestand bleibt getrennt
    k = chat.schreiben(pid, "ki", "Erledigt", name="Test-KI", antwort_auf=[a["id"]])
    beantw = chat.beantwortete_ids(pid)
    assert chat.zustellung(a, ki, beantw) == "beantwortet" and chat.zustellung(b, ki, beantw) == "abgeholt"
    assert chat.zustellung(k, ki, beantw) == ""                       # nur Timos Nachrichten haben einen Zustellstatus
    # chat_lesen und chat_warten liefern ebenfalls aus
    c = chat.schreiben(pid, "timo", "Dritte Bitte", name="Timo")
    _mcp("chat_lesen", projekt=pid)
    assert c["id"] in chat.ki_lesestand(pid)["ids"]
    stand = _mcp("chat_warten", projekt=pid, timeout=0.2)["stand"]
    threading.Timer(0.3, lambda: chat.schreiben(pid, "timo", "Vierte Bitte", name="Timo")).start()
    erg = _mcp("chat_warten", projekt=pid, timeout=10, seit=stand)
    assert not erg["timeout"]
    assert erg["neu"][0]["id"] in chat.ki_lesestand(pid)["ids"]
    ki_verbindung.abmelden(os.getpid())
    ki_verbindung.abmelden(os.getppid())


def test_chat_leiste_zeigt_hoerstatus_und_zustellung(fenster, ws, monkeypatch):
    import os
    from app.ui import chat as chat_ui
    from core.dienste import ki_verbindung
    chat = _chat()
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    leiste = fenster.chat_leiste
    leiste.oeffnen(True)
    w = chat.schreiben(pid, "timo", "Bitte die Tür größer", name="Timo", bezug={"bereich": b, "modell": m, "version": n})
    fenster.chat_pruefen()
    warte(sek=0.3)
    # niemand hört zu: weiß, mit Hinweis und Weg zu den Einstellungen
    assert leiste.hoer_stufe == "weiss" and leiste.status_punkt.text() == "⚪"
    assert "keine KI hört zu" in leiste.status_text.text()
    assert leiste.status_hinweis.isVisible() and leiste.b_ki_verbindung.isVisible()
    blase = leiste.panel.verlauf.blasen[-1]
    assert blase.zustell == "gesendet" and blase.zustell_text.text() == "✓ gesendet" and blase.abhol_hinweis is None
    # nach ca. 2 Minuten ohne Abholung: dezenter Hinweis an der Nachricht
    monkeypatch.setattr(chat_ui, "ABHOLEN_HINWEIS_S", 0)
    leiste.panel.neu_laden()
    blase = leiste.panel.verlauf.blasen[-1]
    assert blase.abhol_hinweis is not None and "Noch nicht abgeholt" in blase.abhol_hinweis.text()
    # KI holt ab → „von KI abgeholt“; antwortet → „beantwortet“
    chat.ki_abgeholt_setzen(pid, [w])
    fenster.chat_pruefen()
    warte(sek=0.2)
    blase = next(x for x in leiste.panel.verlauf.blasen if x.m["id"] == w["id"])
    assert blase.zustell == "abgeholt" and "abgeholt" in blase.zustell_text.text() and blase.abhol_hinweis is None
    chat.schreiben(pid, "ki", "Ist größer", name="Test-KI", bezug={"bereich": b, "modell": m}, antwort_auf=[w["id"]])
    fenster.chat_pruefen()
    warte(sek=0.2)
    blase = next(x for x in leiste.panel.verlauf.blasen if x.m["id"] == w["id"])
    assert blase.zustell == "beantwortet"
    # KI meldet sich an und wartet: grün, ohne Hinweis; eingeklappt als grüner Punkt
    ki_verbindung.melden(pid=os.getpid(), name="Test-KI", modellbau=True, wartet=True)
    fenster.chat_pruefen()
    warte(sek=0.2)
    assert leiste.hoer_stufe == "gruen" and leiste.status_punkt.text() == "🟢"
    assert leiste.status_text.text() == "Test-KI hört zu" and not leiste.status_hinweis.isVisible()
    leiste.oeffnen(False)
    assert leiste.streifen.punkt == "gruen" and "hört zu" in leiste.streifen.toolTip()
    ki_verbindung.melden(pid=os.getpid(), wartet=False)
    fenster.chat_pruefen()
    assert leiste.streifen.punkt == "gelb"
    ki_verbindung.abmelden(os.getpid())
