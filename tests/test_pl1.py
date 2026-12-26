"""PL1: Prüfliste als eigenes Feld (Kachel „✔ Zu prüfen“ + Schublade), große lesbare Einträge, Sprung mit Rückmeldung,
„Noch nicht umgesetzt“, Zähler; dazu der vereinheitlichte allgemeine Wunsch („＋ Wunsch hinzufügen“) und das Übernehmen
ungespeicherter Eingaben beim Nachbessern. Offscreen, nur neutrale Demodaten."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from tests.test_gui import _auswahl, _zweites_modell, fenster, png, warte, ws  # noqa: F401
from tests.test_ui13 import _vorversion_mit_wuenschen


def _seite(fenster, ws):
    daten = _vorversion_mit_wuenschen(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.neu()
    warte(sek=0.3)
    return s, daten


# ---------------------------------------------------------------------------------------------- Prüfliste
def test_eigene_kachel_mit_zaehler_oeffnet_schublade(fenster, ws):
    s, (pid, b, m, n, vd, n2, vd2, m1, m2) = _seite(fenster, ws)
    k = s.pruef_kachel
    assert not k.isHidden() and "3 zu prüfen" in k.info_text() and f"aus v{n}" in k.info_text()
    assert "zu prüfen" not in s.kacheln["wuensche"].info.text()           # nicht mehr in „Deine Wünsche“ gequetscht
    # die Kachel steht in der rechten Spalte direkt unter „Deine Wünsche“
    rl = s.spalte_innen.layout()                                             # LA1: die Spalte rollt (Scrollbereich)
    idx = [rl.indexOf(w) for w in (s.kacheln["wuensche"], k, s.kacheln["anpassen"])]
    assert idx == sorted(idx) and idx[1] == idx[0] + 1
    k.kachel.click()
    warte(sek=0.2)
    assert s.schublade.ist_offen("pruefen") and k.kachel.gewaehlt
    pl = s.pruefliste
    assert pl.gross and pl.isVisibleTo(s) and len(pl.karten) == 3
    assert "3 zu prüfen" in pl.zaehler.text()
    # kein eigener Rollbereich mehr: die Schublade rollt, die Einträge bekommen ihre volle Höhe
    from PySide6.QtWidgets import QScrollArea
    assert not isinstance(pl.liste, QScrollArea)
    for karte in pl.karten:
        assert karte.height() >= karte.minimumSizeHint().height()
        assert karte.text.text.text() == karte.e["text"]                    # ganzer Text, nicht gekürzt
    # in „Deine Wünsche“ führt ein Knopf hierher
    s.schublade_oeffnen("wuensche")
    assert "3 zu prüfen" in s.b_zu_pruefen.text() and s.b_zu_pruefen.isVisibleTo(s)
    s.b_zu_pruefen.click()
    assert s.schublade.ist_offen("pruefen")


def test_eintrag_zeigt_kopf_bild_antwort_und_knoepfe(fenster, ws):
    s, (pid, b, m, n, vd, n2, vd2, m1, m2) = _seite(fenster, ws)
    s.schublade_oeffnen("pruefen")
    warte(sek=0.2)
    karte = s.pruefliste.karte_zu({"version": n, "nr": m1["nr"], "vd": vd})
    assert karte is not None
    assert karte.l_nummer.text() == f"v{n} · Nr. {m1['nr']}" and "Form" in karte.l_meta.text() and karte.l_status.text() == "offen"
    assert karte.bild is not None and karte.bild.width() >= 200          # großes Bild der Stelle
    assert "Griff ist jetzt 4 mm dicker" in karte.antwort.text.text()
    for b_ in (karte.b_springen, karte.b_haken, karte.b_nicht):
        assert b_.isVisibleTo(karte)
        assert b_.geometry().right() <= karte.width()                      # nichts ragt seitlich hinaus
    # Klick aufs Bild vergrößert
    QTest.mouseClick(karte.bild, Qt.LeftButton)
    warte(sek=0.2)
    assert karte.bild.dialog.isVisible() and not karte.bild.dialog.bild.pixmap().isNull()
    karte.bild.dialog.accept()
    # Eintrag ohne eigenes Stellenbild: Vorschau der Version statt nichts
    k2 = s.pruefliste.karte_zu({"version": n, "nr": m2["nr"], "vd": vd})
    assert k2.bild is not None and k2.l_status.text().startswith("laut KI umgesetzt")


def test_lange_antwort_klappt_mit_mehr_auf():
    from app.ui.pruefliste import _Falttext
    lang = "Wort " * 120
    f = _Falttext(lang, "dim", 100)
    assert f.b_mehr is not None and f.text.text().endswith("…") and len(f.text.text()) < 110
    f.b_mehr.click()
    assert f.text.text() == lang.strip() and f.b_mehr.text().startswith("weniger")
    kurz = _Falttext("kurz", "dim", 100)
    assert kurz.b_mehr is None and kurz.text.text() == "kurz"


def test_springen_gibt_sichtbare_rueckmeldung(fenster, ws):
    s, (pid, b, m, n, vd, n2, vd2, m1, m2) = _seite(fenster, ws)
    gesprungen, ziel = [], []
    s.ansicht.kamera_setzen = lambda pos, z: gesprungen.append((pos, z))
    s.ansicht.zielpunkt = lambda p=None: ziel.append(p)
    karte = s.pruefliste.karte_zu({"version": n, "nr": m1["nr"], "vd": vd})
    karte.b_springen.click()
    warte(sek=0.2)
    assert gesprungen[-1] == ([2, 1, 2], [0, 0.5, 0]) and ziel[-1] == [0, 0.5, 0]
    assert s.schublade.ist_offen("pruefen")                                 # Liste bleibt offen
    assert karte.aktiv and karte.l_hier.isVisibleTo(karte)                  # Eintrag hervorgehoben
    assert "Gesprungen" in s.meldung.text() and f"v{n} Nr. {m1['nr']}" in s.meldung.text()
    # Klick auf die Fläche springt ebenso (und hebt dann diesen Eintrag hervor)
    andere = s.pruefliste.karte_zu({"version": n, "nr": m2["nr"], "vd": vd})
    QTest.mouseClick(andere, Qt.LeftButton, pos=QPoint(andere.width() - 6, 6))
    warte(sek=0.1)
    assert andere.aktiv and not karte.aktiv


def test_noch_nicht_umgesetzt_oeffnet_wunschfeld_mit_bezug(fenster, ws):
    from core.dienste import versionen
    s, (pid, b, m, n, vd, n2, vd2, m1, m2) = _seite(fenster, ws)
    karte = s.pruefliste.karte_zu({"version": n, "nr": m1["nr"], "vd": vd})
    karte.b_nicht.click()
    warte(sek=0.2)
    assert s.schublade.ist_offen("wuensche") and s.neu_box.isVisibleTo(s)
    assert s.neu_text.text().startswith(f"Noch nicht umgesetzt (v{n} Nr. {m1['nr']})")
    assert "Bezug" in s.marke_hinweis.text() and s.neu_arten.arten() == ["form"]
    s.neu_text.setText(s.neu_text.text() + "Griff noch 2 mm dicker")
    s.b_marke.click()
    warte(sek=0.2)
    neu = versionen.markierungen_lesen(vd2)
    assert len(neu) == 1 and neu[0]["punkt"] == [0, 0.5, 0] and neu[0]["text"].endswith("Griff noch 2 mm dicker")
    assert neu[0]["arten"] == ["form"]
    assert not versionen.markierungen_lesen(vd)[0].get("geprueft")          # der alte Eintrag bleibt, wie er ist


def test_alles_geprueft_macht_die_kachel_klein(fenster, ws):
    s, (pid, b, m, n, vd, n2, vd2, m1, m2) = _seite(fenster, ws)
    gross = s.pruef_kachel.kachel.minimumHeight()
    for _ in range(3):
        karte = next(k for k in s.pruefliste.karten if k.e["status"] != "geprueft")
        karte.b_haken.click()
        warte(sek=0.1)
    assert "alles geprüft ✓" in s.pruef_kachel.info_text()
    assert s.pruef_kachel.kachel.maximumHeight() < gross + 1 and not s.pruef_kachel.isHidden()
    pl = s.pruefliste
    assert "alles geprüft" in pl.zaehler.text()
    assert pl.b_geprueft is not None and "3 schon geprüft" in pl.b_geprueft.text()
    assert all(k.isHidden() for k in pl.karten)                             # eingeklappt …
    pl.b_geprueft.click()
    assert all(not k.isHidden() for k in pl.karten)                         # … und aufklappbar
    assert all(k.b_haken.text().startswith("↺") and not k.b_nicht.isVisibleTo(k) for k in pl.karten)


def test_entscheiden_nutzt_dasselbe_eintrags_widget(fenster, ws):
    pid, b, m, n, vd, n2, vd2, m1, m2 = _vorversion_mit_wuenschen(fenster, ws)
    from app.ui.pruefliste import PruefEintrag
    fenster.zeige("abnahme")
    warte(sek=0.3)
    ab = fenster.seiten["abnahme"]
    ab.anmerkungen_aufklappen(b, m)
    warte(sek=0.2)
    pl = ab.vorschau.pruefliste
    assert not pl.gross and pl.karten and all(isinstance(k, PruefEintrag) and not k.gross for k in pl.karten)
    karte = next(k for k in pl.karten if k.e.get("nr") == m1["nr"])
    assert karte.bild is not None and karte.bild.width() <= 70               # kompakt bleibt kompakt
    karte.b_nicht.click()                                                    # → 3D, Wunschfeld mit Bezug
    warte(sek=0.4)
    s = fenster.seiten["ansicht"]
    assert fenster.aktuelle_ansicht() == "ansicht" and s.neu_text.text().startswith(f"Noch nicht umgesetzt (v{n}")


# ---------------------------------------------------------------------------------------------- allgemeiner Wunsch
def test_allgemeiner_wunsch_mit_knopf_hinzufuegen(fenster, ws):
    from core.dienste import versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.3)
    s.b_allgemein.click()                                                    # führt zum einen Feld (keine zweite Box)
    warte(sek=0.1)
    assert s.schublade.ist_offen("wuensche") and s.neu_box.isHidden()
    assert not s.b_allg_hinzu.isEnabled()
    s.anmerkung.setPlainText("Insgesamt etwas heller")
    s.anmerkung_arten.setze(["oberflaeche"])
    assert s.b_allg_hinzu.isEnabled() and s.b_allg_hinzu.text() == "＋ Wunsch hinzufügen"
    s.anmerkung.setFocus()
    QTest.keyClick(s.anmerkung, Qt.Key_Return, Qt.ControlModifier)          # Strg+Enter
    warte(sek=0.2)
    mk = versionen.markierungen_lesen(vd)
    assert [x["text"] for x in mk] == ["Insgesamt etwas heller"] and mk[0]["allgemein"] and mk[0]["arten"] == ["oberflaeche"]
    assert s.anmerkung.toPlainText() == "" and s.anmerkung_arten.arten() == []
    assert not versionen.manifest_lesen(vd).get("anmerkung")                # nicht doppelt als freie Anmerkung
    tags = [w for w in s.findChildren(type(s.meldung)) if w.objectName() == "wunsch_ganzes_modell"]
    assert len(tags) == 1 and tags[0].text() == "ganzes Modell"
    assert "Wunsch hinzugefügt" in s.meldung.text()
    assert "Nachbessern" in s.ablauf_hinweis.text() and "Wünsche sammeln" in s.ablauf_hinweis.text()
    # in der Liste änderbar/löschbar wie eine Markierung
    s._wunsch_loeschen(versionen.markierungen_lesen(vd)[0])
    assert versionen.markierungen_lesen(vd) == []


def test_nachbessern_uebernimmt_ungespeicherte_eingaben(fenster, ws):
    """2 Markierungen + 1 allgemeiner Wunsch, der nur im Feld steht, + eine angefangene Markierung → Nachbessern:
    alles steht danach in der Liste, kommt als eigene Wünsche in den Chat und in den Auftrag."""
    from app.ui import entscheidung
    from core.dienste import auftraege, versionen
    from tests.test_ui13 import _chat
    chat = _chat()
    pid, b, m, n, vd = _auswahl(fenster, ws)
    _zweites_modell(ws, pid, b)
    a = auftraege.anlegen(pid, {"titel": "Axt", "bereich": b, "modell": m})
    auftraege.status_setzen(pid, a["id"], "abnahme")
    versionen.markierung_hinzu(vd, "Klinge schärfer", [0, 1, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]}, arten=["form"])
    versionen.markierung_hinzu(vd, "Griff rauer", [0, 0.2, 0], {"pos": [1, 0, 1], "ziel": [0, 0, 0]}, arten=["oberflaeche"])
    fenster.kontext.aktualisieren()
    fenster.kontext.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.3)
    s._markiert([0.5, 0.5, 0], {"pos": [2, 2, 2], "ziel": [0, 0, 0]})       # angefangene dritte Markierung, nicht gespeichert
    s.neu_text.setText("Spitze kürzer")
    s.anmerkung.setPlainText("Stiel etwas länger")                           # allgemeiner Wunsch, nur im Feld
    s.anmerkung_arten.setze(["form"])
    s.nachbessern_menue.exec = lambda *_a, **_k: None                         # Menü nicht modal öffnen
    s._nachbessern_zeigen()
    warte(sek=0.2)
    texte = [x["text"] for x in versionen.markierungen_lesen(vd)]
    assert texte == ["Klinge schärfer", "Griff rauer", "Spitze kürzer", "Stiel etwas länger"]
    assert s.anmerkung.toPlainText() == "" and "übernommen" in s.meldung.text()
    assert entscheidung.wunsch_anzahl(None, s.anmerkung.toPlainText(), s._marken) == 4
    s._ki_beauftragen()
    warte(sek=0.4)
    wuensche = [x["text"] for x in chat.lesen(pid) if x.get("art") == "wunsch"]
    assert wuensche == ["Klinge schärfer", "Griff rauer", "Spitze kürzer", "(allgemein, fürs ganze Modell) Stiel etwas länger"]
    a2 = auftraege.lade(pid, a["id"]) if hasattr(auftraege, "lade") else next(x for x in auftraege.liste(pid) if x["id"] == a["id"])
    assert a2["status"] == "zurueck"
    an = versionen.manifest_lesen(vd)["anmerkung"]
    assert all(t in an for t in texte)


def test_neue_dateien_ohne_private_pfade():
    wurzel = Path(__file__).resolve().parent.parent
    for rel in ("app/ui/pruefliste.py", "tests/test_pl1.py"):
        text = (wurzel / rel).read_text(encoding="utf-8")
        for wort in ("/ho" + "me/", "/me" + "dia/", "@gm" + "ail", "20" + "84"):
            assert wort not in text, (rel, wort)
