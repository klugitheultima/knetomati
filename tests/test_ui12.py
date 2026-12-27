"""UI12: „Entscheiden“ – Filter über „Schon entschieden“ (Arten, Projekte, Bereich, Suche, Sortierung, die letzten N)
und ein Kasten „Alles entschieden“, der sagt, was als Nächstes sinnvoll ist.

Nur neutrale Demodaten (Temp-Werkstatt, Würfel-GLB)."""

from __future__ import annotations

import os
import time

from tests.test_gui import _klick, _doppelklick, fenster, glb_wuerfel, png, warte, ws  # noqa: F401


def _modell(pid, b, name, status="abgenommen", alter=0):
    from core.dienste import projekte, versionen
    m = projekte.modell_anlegen(pid, b, name)
    n, vd = projekte.neue_version(pid, b, m)
    glb_wuerfel(vd / "modell.glb")
    (vd / "vorschau").mkdir(exist_ok=True)
    png(vd / "vorschau" / "ansicht_0.png")
    versionen.manifest_schreiben(vd, {"modell": m, "version": n, "quelle": "ki", "dreiecke": 12, "masse_m": [1, 1, 1],
                                      "materialien": [], "parameter": {}, "lizenz": {"art": "eigen", "hinweise": []}, "status": status})
    t = time.time() - alter
    os.utime(vd / "manifest.json", (t, t))
    return m


def _projekt(name="Testprojekt", bereich="Tests"):
    from core.dienste import projekte
    p = projekte.anlegen(name, "godot")
    return p["id"], projekte.bereich_anlegen(p["id"], bereich)


# ---------------------------------------------------------------- reine Logik
def _v(name, art, zeit, bereich="Tests", projekt="p1"):
    return {"name": name, "modell": name, "bereich_name": bereich, "projekt_name": projekt, "art": art, "zeit": zeit}


def test_filtern_zeigt_nur_die_letzten_n_abgenommenen():
    from app.ui.ansicht_abnahme import FILTER_STANDARD, LETZTE_N, filtern
    liste = [_v(f"a{i}", "abgenommen", i) for i in range(LETZTE_N + 4)] + [_v("z", "zurueck", 1), _v("w", "verworfen", 0)]
    f = dict(FILTER_STANDARD)
    gezeigt, versteckt, anzahl = filtern(liste, f)
    assert versteckt == 4 and len(gezeigt) == LETZTE_N + 2
    assert anzahl == {"vorab": 0, "zurueck": 1, "abgenommen": LETZTE_N + 4, "bereitgestellt": 0, "verworfen": 1}   # VL1: + vorab
    assert gezeigt[0]["name"] == f"a{LETZTE_N + 3}"                         # neueste zuerst
    assert "a0" not in [v["name"] for v in gezeigt]                         # die ältesten Abgenommenen sind eingeklappt
    assert filtern(liste, dict(f, alle_zeigen=True))[1] == 0
    assert len(filtern(liste, f, "a1")[0]) == 3                              # Suche zeigt alle Treffer (a1, a10, a11)
    nur = filtern(liste, dict(f, arten=["zurueck", "verworfen"]))[0]
    assert [v["name"] for v in nur] == ["z", "w"]
    assert [v["name"] for v in filtern(liste, dict(f, sortierung="name", arten=["zurueck", "verworfen"]))[0]] == ["w", "z"]


def test_gewaehlte_projekte():
    from app.ui.ansicht_abnahme import gewaehlte_projekte
    assert gewaehlte_projekte({"projekte": "aktuell"}, "a", ["a", "b"]) == ["a"]
    assert gewaehlte_projekte({"projekte": "alle"}, "a", ["a", "b"]) == ["a", "b"]
    assert gewaehlte_projekte({"projekte": ["b", "weg"]}, "a", ["a", "b"]) == ["b"]
    assert gewaehlte_projekte({"projekte": ["weg"]}, "a", ["a", "b"]) == ["a"]    # gelöschte Projekte: zurück zum aktuellen


# ---------------------------------------------------------------- Oberfläche
def test_filterleiste_klappt_ein_und_merkt_sich_den_zustand(fenster, ws):
    from app import merker
    from app.ui.ansicht_abnahme import LETZTE_N
    from core.dienste import projekte
    pid, b = _projekt()
    for i in range(LETZTE_N + 2):
        _modell(pid, b, f"fertig{i}", alter=100 + i)
    _modell(pid, b, "zurueck1", status="zurueck", alter=5)
    bereit = _modell(pid, b, "geliefert", alter=1)
    projekte.modell_speichern(pid, b, bereit, {"status": "bereitgestellt"})
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    warte(sek=0.2)
    assert e.filter.isVisibleTo(e) and e.fertig_titel.isVisibleTo(e)
    assert len(e._fertig_kacheln) == 1 + LETZTE_N                            # 1 zurückgegeben + die letzten N Abgenommenen/Bereitgestellten
    assert e.b_mehr.isVisibleTo(e) and "3 weitere" in e.b_mehr.text()
    assert e.filter.chips["abgenommen"].text() == f"Abgenommen ({LETZTE_N + 2})"
    assert e.filter.chips["bereitgestellt"].text() == "Bereitgestellt (1)"
    assert e._fertige[0]["modell"] == bereit and e._fertig_kacheln[0].projekt_schild is None   # neueste zuerst, ein Projekt: kein Schild
    _klick(e.b_mehr)
    assert len(e._fertig_kacheln) == LETZTE_N + 4 and merker.wert("entscheiden_filter")["alle_zeigen"] is True
    e.filter.chips["abgenommen"].setChecked(False)                          # Abgenommene ausblenden
    assert {v["art"] for v in e._fertige} == {"zurueck", "bereitgestellt"}
    assert merker.wert("entscheiden_filter")["arten"] == ["vorab", "zurueck", "bereitgestellt", "verworfen"]
    e.filter.suche.setText("geliefert")
    assert [v["modell"] for v in e._fertige] == [bereit]
    e.filter.suche.setText("gibtsnicht")
    assert e.filter_leer.isVisibleTo(e) and not e._fertig_kacheln
    e.filter.suche.clear()
    from app.ui.ansicht_abnahme import AbnahmeAnsicht
    neu = AbnahmeAnsicht(fenster, k)                                          # gespeicherter Zustand wird beim Start übernommen
    assert not neu.filter.chips["abgenommen"].isChecked() and neu.filter.f["alle_zeigen"] is True
    neu.deleteLater()


def test_alle_projekte_mit_projekt_schild_und_wechsel(fenster, ws):
    pid, b = _projekt("Erstes")
    _modell(pid, b, "hier")
    pid2, b2 = _projekt("Zweites", "Kram")
    fremd = _modell(pid2, b2, "dort")
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    warte(sek=0.2)
    assert [v["modell"] for v in e._fertige] == ["hier"]
    e.filter.setze_projekte("alle")
    assert {v["projekt"] for v in e._fertige} == {pid, pid2} and e.filter.b_projekte.text().startswith("Projekte: alle")
    assert all(c.projekt_schild is not None for c in e._fertig_kacheln)
    assert e.filter.bereich.count() == 3                                      # „Alle Bereiche“, Kram, Tests
    karte = next(c for c in e._fertig_kacheln if c.version["projekt"] == pid2)
    assert "Zweites" in karte.projekt_schild.text()
    _klick(karte)                                                              # Klick auf eine fremde Karte wechselt ins Projekt
    assert k.projekt == pid2 and k.modell == fremd and e.vorschau.name.text() == "dort"
    assert {v["projekt"] for v in e._fertige} == {pid, pid2}                 # Übersicht bleibt bei „alle Projekte“
    e.filter.setze_projekte([pid])                                            # Mehrfachauswahl (hier: nur das erste)
    assert [v["modell"] for v in e._fertige] == ["hier"] and e._fertig_kacheln[0].projekt_schild is not None
    karte = e._fertig_kacheln[0]
    _doppelklick(karte)
    assert k.projekt == pid and fenster.aktuelle_ansicht() == "ansicht" and k.modell == "hier"


def test_alles_entschieden_erklaert_den_naechsten_schritt(fenster, ws):
    """LE1: schlanke Zeile; „👉 Braucht dich“ nur für den Eingang, „bei der KI“ ist reine Info ohne Knopf."""
    from core.dienste import auftraege
    pid, b = _projekt()
    _modell(pid, b, "fertig")
    a1 = auftraege.anlegen(pid, {"titel": "Eins", "bereich": b, "weg": "ki"})
    auftraege.anlegen(pid, {"titel": "Zwei", "bereich": b, "weg": "ki"})
    auftraege.status_setzen(pid, a1["id"], "zurueck", "bitte nachbessern")
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    warte(sek=0.2)
    leer = e.leer
    assert leer.isVisibleTo(e) and leer.titel.text() == "✓ Alles entschieden · 1 von 1"
    assert leer.b_braucht.isVisibleTo(e) and leer.b_braucht.text() == "👉 Braucht dich (1)"
    assert leer.unterwegs.text() == "Unterwegs: 1 bei der KI"
    assert "Eigenes Bild" in leer.b_werkstatt.text() and leer.sizeHint().height() < 100
    _klick(leer.b_braucht)                                   # nur Aufträge → Tafel mit Filter „Nur was mich braucht“
    assert fenster.aktuelle_ansicht() == "auftraege" and fenster.seiten["auftraege"].nur_ich_an()
    fenster.zeige("abnahme")
    _klick(leer.b_werkstatt)
    assert fenster.aktuelle_ansicht() == "werkstatt"
    for a in auftraege.liste(pid):
        auftraege.status_setzen(pid, a["id"], "verworfen", "weg")
    k.aktualisieren()
    fenster.zeige("abnahme")                               # AB1: versteckt baut „Entscheiden“ erst beim Zeigen neu
    assert not leer.b_braucht.isVisibleTo(e) and not leer.unterwegs.isVisibleTo(e)
