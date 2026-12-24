"""UI9: Abschicken/Speichern während des Diktats – erst übertragen, dann mit vollem Text speichern.

Attrappe statt Mikrofon und Whisper, nur neutrale Demodaten."""

from __future__ import annotations

import threading

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from tests.test_gui import fenster, modell_mit_version, warte, ws  # noqa: F401


class _Mikro:
    """Attrappe: Aufnahme startet sofort; stop() wartet, bis der Test ``frei`` setzt (Übertragung sichtbar)."""

    def __init__(self, ergebnis="und der Rest", fehler=None):
        self.ergebnis, self.fehler = ergebnis, fehler
        self.laeuft = False
        self.starts = self.stops = 0
        self.frei = threading.Event()
        self._modell = object()

    def verfuegbar(self):
        return True, "bereit"

    def start(self):
        self.starts += 1
        self.laeuft = True

    def stop(self):
        self.stops += 1
        self.laeuft = False
        assert self.frei.wait(5)
        if self.fehler:
            raise RuntimeError(self.fehler)
        return self.ergebnis


@pytest.fixture
def mikro(monkeypatch):
    import app.ui.diktat_knopf as dk
    m = _Mikro()
    monkeypatch.setattr(dk, "_diktat", m)
    return m


def _aufnahme(knopf):
    knopf.setChecked(True)
    assert warte(lambda: "sprich jetzt" in knopf.toolTip(), 3)


def test_feedback_senden_waehrend_aufnahme_uebertraegt_erst(fenster, mikro):
    from app.ui.dialoge import FeedbackDialog
    from core.dienste import feedback
    d = FeedbackDialog(fenster, fenster.kontext)
    d.show()
    d.text.setPlainText("Der Knopf")
    _aufnahme(d.text._diktat_knopf)
    d.ok.click()                                            # Senden, während noch aufgenommen wird
    warte(sek=0.2)
    assert not mikro.laeuft and mikro.stops == 1             # Aufnahme beendet
    assert d.isVisible() and not d.ok.isEnabled() and "wird übertragen" in d.ok.text()
    assert feedback.liste() == []                           # noch nichts mit halbem Text gespeichert
    mikro.frei.set()
    assert warte(lambda: feedback.liste(), 3)
    assert feedback.holen(feedback.liste()[0]["id"])["text"] == "Der Knopf und der Rest"
    assert mikro.stops == 1 and mikro.starts == 1


def test_wunsch_speichern_per_strg_enter_waehrend_aufnahme(fenster, ws, mikro):
    from core.dienste import versionen
    pid, b, m, n, vd = modell_mit_version(ws)
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s._markiert([0.1, 0.2, 0.3], {"pos": [2, 2, 2], "ziel": [0, 0, 0]})
    warte(sek=0.2)
    _aufnahme(s.neu_text._diktat_knopf)                      # Feld leer, nur gesprochen
    s.neu_text.setFocus()
    QTest.keyClick(s.neu_text, Qt.Key_Return, Qt.ControlModifier)
    warte(sek=0.2)
    assert s.neu_box.isVisible() and not s.b_marke.isEnabled() and "wird übertragen" in s.b_marke.text()
    assert versionen.markierungen_lesen(vd) == []
    mikro.ergebnis = "Ecke runder machen"
    mikro.frei.set()
    assert warte(lambda: versionen.markierungen_lesen(vd), 3)
    assert versionen.markierungen_lesen(vd)[0]["text"] == "Ecke runder machen"
    assert s.b_marke.isEnabled() and s.b_marke.text() == "＋ Wunsch speichern" and s.neu_text.text() == ""


def test_nichts_verstanden_und_feld_leer_gibt_hinweis(fenster, mikro):
    from app.ui.dialoge import FeedbackDialog
    from core.dienste import feedback
    d = FeedbackDialog(fenster, fenster.kontext)
    d.show()
    kn = d.text._diktat_knopf
    _aufnahme(kn)
    mikro.ergebnis = ""
    mikro.frei.set()
    d.ok.click()
    assert warte(lambda: not kn.aktiv(), 3)
    warte(sek=0.1)
    assert feedback.liste() == [] and d.isVisible() and d.ok.isEnabled() and d.ok.text() == "Senden"
    assert "Feld ist leer" in kn.toolTip()


def test_feedback_ohne_text_sagt_es_deutlich(fenster):
    from app.ui.dialoge import FeedbackDialog
    d = FeedbackDialog(fenster, fenster.kontext)
    d.show()
    d.ok.click()
    assert d.isVisible() and d.hinweis.isVisible() and "diktiere" in d.hinweis.text()


def test_uebertragung_fehlgeschlagen_text_bleibt_nichts_gesendet(fenster, mikro):
    from app.ui.dialoge import FeedbackDialog
    from core.dienste import feedback
    d = FeedbackDialog(fenster, fenster.kontext)
    d.show()
    d.text.setPlainText("Getippter Anfang")
    kn = d.text._diktat_knopf
    _aufnahme(kn)
    mikro.fehler = "Modell kaputt"
    mikro.frei.set()
    d.ok.click()
    assert warte(lambda: not kn.aktiv(), 3)
    warte(sek=0.1)
    assert feedback.liste() == [] and d.isVisible()
    assert d.text.toPlainText() == "Getippter Anfang" and d.ok.isEnabled()
    assert "fehlgeschlagen" in kn.toolTip() and "nichts abgeschickt" in kn.toolTip()


def test_ohne_diktat_wird_sofort_ausgefuehrt_und_doppelt_nur_einmal(fenster, mikro):
    from PySide6.QtWidgets import QLineEdit, QPushButton
    from app.ui.diktat_knopf import DiktatKnopf, nach_diktat
    z = QLineEdit()
    kn = DiktatKnopf(z)
    b = QPushButton("Speichern")
    aufrufe = []
    assert nach_diktat(z, lambda: aufrufe.append(z.text()), b) is True and aufrufe == [""]
    z.setText("Kiste")
    _aufnahme(kn)
    assert nach_diktat(z, lambda: aufrufe.append(z.text()), b) is False
    assert nach_diktat(z, lambda: aufrufe.append(z.text()), b) is False     # Enter + Klick: nicht doppelt
    mikro.frei.set()
    assert warte(lambda: len(aufrufe) == 2, 3)
    warte(sek=0.2)
    assert aufrufe == ["", "Kiste und der Rest"] and b.text() == "Speichern" and b.isEnabled()


def test_dialog_schliessen_haelt_die_aufnahme_an(fenster, mikro):
    from app.ui.dialoge import FeedbackDialog
    d = FeedbackDialog(fenster, fenster.kontext)
    d.show()
    _aufnahme(d.text._diktat_knopf)
    mikro.frei.set()
    d.reject()                                              # Abbrechen während der Aufnahme
    assert warte(lambda: mikro.stops == 1 and not mikro.laeuft, 3)          # Mikrofon bleibt nicht offen


# ---------------------------------------------------------------- allgemeiner Wunsch ohne Stelle
def test_versionen_allgemeiner_wunsch_ohne_punkt(ws):
    from core.dienste import versionen
    vd = ws / "vtest"
    vd.mkdir()
    alt = versionen.markierung_hinzu(vd, "Kante runder", [0, 1, 2], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    neu = versionen.markierung_hinzu(vd, "Insgesamt heller", None, None, arten=["oberflaeche"])
    assert "allgemein" not in alt and alt["punkt"] == [0.0, 1.0, 2.0] and alt["kamera"]["pos"] == [1, 1, 1]
    assert neu["allgemein"] is True and "punkt" not in neu and "kamera" not in neu and neu["nr"] == 2
    assert versionen.markierung_erledigt(vd, 2) and versionen.markierung_aendern(vd, 2, text="Etwas heller")
    weg = versionen.markierung_loeschen(vd, 2)
    assert versionen.markierung_wiederherstellen(vd, weg)
    assert versionen.markierungen_lesen(vd)[-1]["text"] == "Etwas heller"


def test_wunsch_text_markiert_allgemeine_wuensche():
    from app.ui import entscheidung
    marken = [{"nr": 1, "text": "Ecke runder", "punkt": [0, 0, 0]},
              {"nr": 2, "text": "Insgesamt heller", "allgemein": True, "arten": ["oberflaeche"]}]
    t = entscheidung.wunsch_text(None, "", marken)
    assert t.startswith("1) Ecke runder; 2) (allgemein, ohne Stelle) [")
    assert "Insgesamt heller" in t and entscheidung.wunsch_anzahl(None, "", marken) == 2
    assert entscheidung.wunsch_arten(None, marken, []) == ["oberflaeche"]


def test_allgemeiner_wunsch_in_der_3d_ansicht(fenster, ws, mikro):
    from core.dienste import versionen
    pid, b, m, n, vd = modell_mit_version(ws)
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    gesendet = []
    s.ansicht.setze_markierungen = lambda liste: gesendet.append(list(liste))
    versionen.markierung_hinzu(vd, "Ecke runder", [0.1, 0.2, 0.3], {"pos": [2, 2, 2], "ziel": [0, 0, 0]})
    s.allgemeiner_wunsch()
    warte(sek=0.1)
    assert s.neu_box.isVisible() and "Allgemeiner Wunsch" in s.marke_hinweis.text()
    s.neu_text.setText("Insgesamt")
    _aufnahme(s.neu_text._diktat_knopf)
    s.b_marke.click()                                      # Speichern beendet das Diktat
    mikro.ergebnis = "etwas heller"
    mikro.frei.set()
    assert warte(lambda: len(versionen.markierungen_lesen(vd)) == 2, 3)
    neu = versionen.markierungen_lesen(vd)[-1]
    assert neu["text"] == "Insgesamt etwas heller" and neu["allgemein"] is True and "punkt" not in neu
    assert not s.neu_box.isVisible() and s._neu_allgemein is False
    warte(sek=0.1)
    assert all(x.get("punkt") for x in gesendet[-1]) and [x["nr"] for x in gesendet[-1]] == [1]   # kein Marker fürs 💬
    nummern = [w.text() for w in s.findChildren(type(s.marke_hinweis)) if w.property("rolle") == "nr"]
    assert "💬" in nummern and "1" in nummern
    s._springe(neu)                                        # ohne Kamera: kein Absturz
    s._erledigt(neu)
    assert versionen.markierungen_lesen(vd)[-1]["erledigt"] is True
    s._wunsch_loeschen(versionen.markierungen_lesen(vd)[-1])
    assert len(versionen.markierungen_lesen(vd)) == 1
