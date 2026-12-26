"""Allgemeiner Wunsch per Diktat: „＋ Wunsch hinzufügen“ ist schon während der Aufnahme klickbar – ein Klick stoppt
die Aufnahme, überträgt und übernimmt den Wunsch (kein zweiter Klick auf 🎤). Offscreen, Diktat simuliert."""

from __future__ import annotations

from tests.test_gui import _auswahl, fenster, warte, ws  # noqa: F401


def test_wunsch_hinzufuegen_waehrend_des_diktats(fenster, ws):
    from core.dienste import versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.3)
    s.b_allgemein.click()
    warte(sek=0.1)
    k = s.anmerkung._diktat_knopf
    assert not s.b_allg_hinzu.isEnabled()                                    # leer, kein Diktat
    k._uebertraegt = True                                                     # Diktat läuft (simuliert)
    s._allg_knopf_aktualisieren()
    assert s.b_allg_hinzu.isEnabled()                                         # schon klickbar, Feld noch leer
    s.b_allg_hinzu.click()                                                    # stoppt/überträgt, merkt sich die Aktion
    warte(sek=0.1)
    assert k._danach is not None and not s.b_allg_hinzu.isEnabled()
    assert "übertragen" in s.b_allg_hinzu.text()
    assert versionen.markierungen_lesen(vd) == []
    k._uebertraegt = False                                                    # Übertragung fertig
    k._einfuegen("Rahmen etwas dunkler")
    k._danach_ausfuehren(True)
    warte(sek=0.2)
    mk = versionen.markierungen_lesen(vd)
    assert [x["text"] for x in mk] == ["Rahmen etwas dunkler"] and mk[0]["allgemein"]
    assert s.anmerkung.toPlainText() == "" and not s.b_allg_hinzu.isEnabled()
    assert s.b_allg_hinzu.text() == "＋ Wunsch hinzufügen"
