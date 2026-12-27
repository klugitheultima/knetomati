"""PG1: Fortschritt der KI-Arbeit – auftrag_bearbeitung mit Schritt/nr/von/prozent, Warteschlange der KI, Anzeige in der
Fußzeile, auf den Karten der Auftragstafel und in den Auftrags-Köpfen von Werkstatt und 3D.

Nur synthetische Daten."""

from __future__ import annotations

import json
from datetime import timedelta

from tests.test_gui import fenster, modell_mit_version, warte, ws  # noqa: F401
from tests.test_ui5 import _oeffne_auftraege


def _projekt(name="Demoprojekt"):
    from core.dienste import projekte
    p = projekte.anlegen(name, "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Zubehoer")
    return p, b


def _auftrag(p, b, titel, weg="skript", status=None, modell=True):
    from core.dienste import auftraege, projekte
    m = projekte.modell_anlegen(p, b, titel) if modell else None
    a = auftraege.anlegen(p, {"titel": titel, "bereich": b if modell else None, "modell": m, "weg": weg,
                              "absender": "Demo", "beschreibung": "Demo."})
    if status:
        auftraege.status_setzen(p, a["id"], status)
    return a["id"], m


# ---------------------------------------------------------------------------------------------- Kern
def test_fortschritt_melden_haelt_seit_und_merkt_schritte(ws):
    from core.dienste import auftraege, chat
    p, b = _projekt()
    aid, _m = _auftrag(p, b, "Demo-Kiste", status="in_arbeit")
    a = auftraege.bearbeitung_setzen(p, aid, "W1", bis=60)
    seit = a["bearbeitung"]["seit"]
    a = auftraege.bearbeitung_setzen(p, aid, "W1", schritt="Grundform bauen", nr=1, von=4)
    a = auftraege.bearbeitung_setzen(p, aid, "W1", schritt="Grundform bauen", nr=1, prozent=40)
    a = auftraege.bearbeitung_setzen(p, aid, "W1", schritt="  Dach   bauen ", nr=2)
    bb = a["bearbeitung"]
    assert bb["seit"] == seit and bb["bis"]                        # dieselbe Sitzung: „seit“ und „bis“ bleiben
    assert bb["schritt"] == "Dach bauen" and bb["nr"] == 2 and bb["von"] == 4
    assert "prozent" not in bb                                     # Prozent gilt nur im selben Schritt
    assert [(s["schritt"], s["nr"]) for s in bb["schritte"]] == [("Grundform bauen", 1), ("Dach bauen", 2)]
    assert bb["schritte"][0]["prozent"] == 40                      # derselbe Schritt: Stand nachgezogen, kein neuer Eintrag
    texte = [m["text"] for m in chat.lesen(p) if m["text"].startswith("🛠")]
    assert len(texte) == 1                                         # Fortschritt = keine weitere Chat-Nachricht
    # andere Sitzung: neu „seit“
    a2 = auftraege.bearbeitung_setzen(p, aid, "W2", schritt="Prüfen")
    assert a2["bearbeitung"]["wer"] == "W2" and "schritte" in a2["bearbeitung"] and len(a2["bearbeitung"]["schritte"]) == 1
    for _ in range(20):
        auftraege.bearbeitung_setzen(p, aid, "W2", schritt=f"S{_}", nr=_ + 1)
    assert len(auftraege.lade(p, aid)["bearbeitung"]["schritte"]) == auftraege.VERLAUF_MAX
    for falsch in ({"nr": 0}, {"von": "x"}, {"prozent": "viel"}):
        try:
            auftraege.bearbeitung_setzen(p, aid, "W2", **falsch)
        except ValueError:
            pass
        else:
            raise AssertionError(falsch)
    assert auftraege.bearbeitung_setzen(p, aid, "W2", prozent=250)["bearbeitung"]["prozent"] == 100
    assert auftraege.bearbeitung_setzen(p, aid, "W2", nr=9, von=3)["bearbeitung"]["von"] == 9    # nr > von: von wächst mit


def test_fortschritt_anteil_und_stille():
    from core.dienste import auftraege
    from core.dienste import nachtbetrieb as nb
    t = nb.jetzt()
    f = auftraege.fortschritt({"wer": "W", "seit": nb._iso(t), "gemeldet": nb._iso(t), "nr": 3, "von": 6}, t)
    assert abs(f["anteil"] - 2.5 / 6) < 1e-9 and f["still_min"] is None
    assert auftraege.fortschritt({"wer": "W", "prozent": 75, "nr": 1, "von": 6}, t)["anteil"] == 0.75
    assert auftraege.fortschritt({"wer": "W", "schritt": "x"}, t)["anteil"] is None             # unbestimmt
    alt = nb._iso(t - timedelta(minutes=25))
    assert auftraege.fortschritt({"wer": "W", "seit": alt, "gemeldet": alt}, t)["still_min"] == 25
    assert auftraege.fortschritt({"wer": "W", "seit": alt, "gemeldet": nb._iso(t)}, t)["still_min"] is None


def test_warteschlange_reihenfolge_wie_regel_4(ws):
    from core.dienste import auftraege
    p, b = _projekt()
    a_ein, _ = _auftrag(p, b, "Eins Eingang")
    a_frei, _ = _auftrag(p, b, "Zwei Frei", status="freigegeben")
    a_zur, _ = _auftrag(p, b, "Drei Zurueck", weg="ki", status="zurueck")
    _auftrag(p, b, "Vier Kneten", weg="ki", status="freigegeben")          # knetet das Programm selbst
    _auftrag(p, b, "Fuenf Hand", weg="hand", status="freigegeben")
    _auftrag(p, b, "Sechs Fertig", status="bereitgestellt")
    a_lauf, _ = _auftrag(p, b, "Sieben Laeuft", status="in_arbeit")         # ohne Meldung
    a_meld, _ = _auftrag(p, b, "Acht Gemeldet", status="in_arbeit")
    auftraege.bearbeitung_setzen(p, a_meld, "W1", schritt="Clips prüfen", nr=3, von=6)
    q = auftraege.ki_warteschlange(sperren=[])
    assert [e["id"] for e in q["als_naechstes"]] == [a_zur, a_frei, a_ein]
    arbeit = {e["id"]: e for e in q["in_arbeit"]}
    assert set(arbeit) == {a_lauf, a_meld}
    assert arbeit[a_meld]["schritt"] == "Clips prüfen" and arbeit[a_meld]["wer"] == "W1" and not arbeit[a_meld]["gemeldet_fehlt"]
    assert arbeit[a_lauf]["gemeldet_fehlt"] and arbeit[a_lauf]["anteil"] is None
    auftraege.bearbeitung_beenden(p, a_meld)                       # Status bleibt „in Arbeit“: ohne Fortschritt
    assert next(e for e in auftraege.ki_warteschlange(sperren=[])["in_arbeit"] if e["id"] == a_meld)["gemeldet_fehlt"]
    # abgelaufene Meldung zählt nicht
    auftraege.aendern(p, a_ein, bearbeitung={"wer": "Alt", "seit": "2020-01-01T10:00:00+01:00", "bis": "2020-01-01T11:00:00+01:00"})
    assert a_ein not in {e["id"] for e in auftraege.ki_warteschlange(sperren=[])["in_arbeit"]}


def test_mcp_auftrag_bearbeitung_mit_fortschritt(ws):
    import mcp_server
    from core.dienste import auftraege
    p, b = _projekt()
    aid, _ = _auftrag(p, b, "Demo-Kiste")

    def ruf(**args):
        return mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                  "params": {"name": "auftrag_bearbeitung",
                                             "arguments": {"projekt": p, "auftrag_id": aid, **args}}})["result"]
    r = ruf(wer="W1", schritt="Prüfbilder rendern", nr=5, von=6, prozent=80)
    assert not r.get("isError")
    bb = json.loads(r["content"][0]["text"])["bearbeitung"]
    assert (bb["schritt"], bb["nr"], bb["von"], bb["prozent"]) == ("Prüfbilder rendern", 5, 6, 80)
    assert ruf(wer="W1", nr=0).get("isError")
    ruf(fertig=True)
    assert "bearbeitung" not in auftraege.lade(p, aid)
    schema = next(t for t in mcp_server.TOOLS if t[0] == "auftrag_bearbeitung")[2]["properties"]
    assert {"schritt", "nr", "von", "prozent"} <= set(schema)


# ---------------------------------------------------------------------------------------------- Texte
def test_texte_kompakt():
    from app.ui import ki_fortschritt as kf
    e = {"titel": "Sammler", "wer": "W1", "schritt": "Clips prüfen", "nr": 3, "von": 6, "anteil": 0.4, "still_min": None}
    assert kf.schritt_text(e) == "Clips prüfen (3/6)" and kf.kloetzchen(e) == "▓▓▓░░░"
    t = kf.fuss_text({"in_arbeit": [e], "als_naechstes": [{}, {}]})
    assert t == "🤖 KI arbeitet an 1 · Sammler: Clips prüfen (3/6) ▓▓▓░░░ · +2 in der Warteschlange"
    assert "keine Meldung seit 25 min" in kf.fuss_text({"in_arbeit": [{**e, "still_min": 25}]})
    assert kf.fuss_text({"in_arbeit": [], "als_naechstes": []}) == ""
    assert kf.schritt_text({"gemeldet_fehlt": True}) == "noch keine Fortschrittsmeldung"
    assert kf.kloetzchen({"anteil": None}) == ""


# ---------------------------------------------------------------------------------------------- Oberfläche
def test_fusszeile_liste_und_klick(fenster, ws):
    from app.ui import ki_fortschritt as kf
    from core.dienste import auftraege
    p, b = _projekt()
    aid, m = _auftrag(p, b, "Demo-Kiste", status="zurueck")
    _auftrag(p, b, "Demo-Fass", status="freigegeben")
    leiste = fenster.f_ki
    kf.stand().aktualisieren()
    assert leiste.isVisible() and "nichts in Arbeit" in leiste.knopf.text() and "2 in der Warteschlange" in leiste.knopf.text()
    auftraege.bearbeitung_setzen(p, aid, "W1", schritt="Dach bauen", nr=2, von=4)
    kf.stand().aktualisieren()
    assert leiste.knopf.text().startswith("🤖 KI arbeitet an 1 · Demo-Kiste: Dach bauen (2/4)")
    assert not leiste.balken.unbestimmt() and leiste.balken.value() == 375
    auftraege.bearbeitung_setzen(p, aid, "W1", schritt="Nacharbeit", nr=None)
    auftraege.aendern(p, aid, bearbeitung={**auftraege.lade(p, aid)["bearbeitung"], "nr": None, "von": None})
    kf.stand().aktualisieren()
    assert leiste.balken.unbestimmt()                               # kein Prozent, keine Schritte: unbestimmt
    leiste.knopf.click()
    assert warte(lambda: leiste.liste.isVisible(), 2)
    namen = [x.eintrag["titel"] for x in leiste.liste.eintraege]
    assert namen == ["Demo-Kiste", "Demo-Fass"]
    leiste.liste.eintraege[0].click()                               # öffnet den Auftrag (noch keine Version: Werkstatt)
    assert warte(lambda: fenster.aktuelle_ansicht() == "werkstatt", 3)
    assert fenster.kontext.projekt == p and fenster.kontext.modell == m
    wb = fenster.seiten["werkstatt"].werkbank
    assert warte(lambda: wb.ki_fortschritt.isVisible(), 3)          # Kopf der Werkstatt: Schritt und Balken
    assert "W1" in wb.ki_fortschritt.text.text() and "Nacharbeit" in wb.ki_fortschritt.text.text()
    auftraege.bearbeitung_beenden(p, aid)
    kf.stand().aktualisieren()
    assert warte(lambda: not wb.ki_hinweis.isVisible() or not wb.ki_fortschritt.isVisible(), 3)


def test_tafel_karte_zieht_balken_ohne_neuaufbau(fenster, ws):
    from core.dienste import auftraege
    p, b = _projekt()
    aid, _ = _auftrag(p, b, "Demo-Kiste", status="in_arbeit")
    auftraege.bearbeitung_setzen(p, aid, "W1", schritt="Grundform", nr=1, von=4)
    av = _oeffne_auftraege(fenster, p)
    av.neu()
    karte = av._karten[aid]
    assert not karte._ki.isHidden() and "Grundform (1/4)" in karte._ki.text.text() and "W1" in karte._ki.text.text()
    assert "seit " in karte._ki.text.text()
    auftraege.bearbeitung_setzen(p, aid, "W1", schritt="Dach", nr=3)
    av._pruefe_aussen()
    assert av._karten[aid] is karte                                 # nur der Balken, keine neue Tafel
    assert "Dach (3/4)" in karte._ki.text.text() and karte._ki.balken.value() == 625
    auftraege.bearbeitung_beenden(p, aid)
    av._pruefe_aussen()
    ki = av._karten[aid]._ki                                         # Status bleibt „in Arbeit“: ohne Meldung, unbestimmt
    assert "noch keine Fortschrittsmeldung" in ki.text.text() and ki.balken.unbestimmt()


def test_3d_kopf_zeigt_ki_fortschritt(fenster, ws):
    from app.ui import ki_fortschritt as kf
    from core.dienste import auftraege
    p, b, m, n, _vd = modell_mit_version(ws, "Demowuerfel")
    a = auftraege.anlegen(p, {"titel": "Demo Wuerfel neu", "bereich": b, "modell": m, "weg": "skript", "absender": "Demo"})
    auftraege.status_setzen(p, a["id"], "zurueck")
    auftraege.bearbeitung_setzen(p, a["id"], "W3", schritt="Kanten fasen", prozent=50)
    kf.stand().aktualisieren()
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.neu()
    assert warte(lambda: s.ki_fortschritt.isVisible(), 3)
    t = s.ki_fortschritt.text.text()
    assert "Wird gerade von einer KI-Sitzung gebaut" in t and "W3" in t and "Kanten fasen (50 %)" in t
    assert s.ki_fortschritt.balken.value() == 500


def test_unbestimmter_balken_laeuft_ruhig(fenster):
    """Timo 27.12.: Ohne Prozentwert gleitet ein Stück langsam von links nach rechts (kein Hin und Her, keine Hektik)."""
    from app.ui.ki_fortschritt import KiBalken
    b = KiBalken(200)
    b.setze(None)
    assert b.unbestimmt() and b.maximum() == 1000          # kein setRange(0, 0) mehr (Qts schnelle Animation)
    assert KiBalken.DURCHLAUF_S >= 4
    KiBalken._phase = 0.4
    v1 = b.stueck()
    KiBalken._ticken()
    v2 = b.stueck()
    assert v2[1] > v1[1]                                   # wandert nach rechts
    assert v2[1] - v1[1] < 0.05                            # ruhig
    KiBalken._phase = 0.999
    KiBalken._ticken()
    assert b.stueck()[0] == 0.0                            # beginnt wieder links
    b.grab()                                               # Zeichnen ohne Fehler
    b.setze(0.5)
    assert not b.unbestimmt() and b.value() == 500
