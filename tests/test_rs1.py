"""RS1: Runde intuitiv abschließen – großer Knopf „🏁 Fertig – an die KI geben“, wenn alles entschieden ist; Hinweis
„📋 Plan zur Runde n wartet auf dich“ mit Ton und Countdown; Plan-Frist (10 min) im Kern und über MCP. Nur neutrale
Demodaten."""

from __future__ import annotations

import time
from pathlib import Path

from tests.test_gui import _klick, fenster, warte, ws  # noqa: F401
from tests.test_ru1 import _mcp, _projekt


def _runde_mit_plan(p, b, frage=False, zeit=None):
    """Runde 1 (eine Rückgabe) abschließen und den Plan der KI dazu schreiben."""
    from core.dienste import chat, runden
    runden.urteil(p, "zurueck", b, "kleinwagen", 1)
    ende = runden.abschliessen(p)
    plan = chat.schreiben(p, "ki", "Plan: Kleinwagen – Räder größer.\nQuerbezüge: keine.", name="KI",
                          antwort_auf=[ende["id"]], frage=frage, zeit=zeit)
    return ende, plan


def _alt(sek: float) -> str:
    from datetime import datetime
    return datetime.fromtimestamp(time.time() - sek).astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------------------------- Kern
def test_plan_status_frist_und_auto_start(ws):
    from core.dienste import chat, runden
    p, b, _ids = _projekt()
    assert runden.plan_status(p)["status"] == "kein_plan"
    ende, plan = _runde_mit_plan(p, b)
    jetzt = time.time()
    st = runden.plan_status(p, jetzt=jetzt)
    assert st["runde"] == 1 and st["plan"] == plan["id"] and st["status"] == "wartet"
    assert not st["darf_starten"] and not st["auto_start"] and 590 <= st["rest_s"] <= runden.PLAN_FRIST_S
    assert st["frist"] and "passt, los" in st["hinweis"]
    assert runden.plan_ablauf_pruefen(p, jetzt=jetzt + 60) == []            # Frist läuft noch: keine Meldung
    spaeter = jetzt + runden.PLAN_FRIST_S + 5
    st = runden.plan_status(p, jetzt=spaeter)
    assert st["status"] == "frist_um" and st["auto_start"] and st["darf_starten"] and st["rest_s"] == 0
    out = runden.plan_ablauf_pruefen(None, jetzt=spaeter)                   # ohne Projekt: alle Projekte
    assert len(out) == 1 and out[0]["text"] == "⏱ Plan zur Runde 1: keine Rückmeldung – KI startet"
    assert out[0]["von"] == "system" and out[0]["plan_frist"] == 1 and not out[0].get("braucht_antwort")
    assert runden.plan_ablauf_pruefen(p, jetzt=spaeter + 30) == []          # nie doppelt
    assert sum(1 for m in chat.alle(p) if m.get("plan_frist")) == 1
    # „passt, los“ gilt sofort – auch nach Fristende
    runden.plan_bestaetigen(p, plan)
    st = runden.plan_status(p, jetzt=jetzt)
    assert st["status"] == "bestaetigt" and st["bestaetigt"] and st["darf_starten"]


def test_plan_bestaetigt_vor_frist_und_alte_plaene_ohne_meldung(ws):
    from core.dienste import chat, runden
    p, b, _ids = _projekt()
    _ende, plan = _runde_mit_plan(p, b)
    runden.plan_bestaetigen(p, plan)
    st = runden.plan_status(p)
    assert st["status"] == "bestaetigt" and st["darf_starten"] and not st["auto_start"]
    assert runden.plan_ablauf_pruefen(p, jetzt=time.time() + 5 * runden.PLAN_FRIST_S) == []
    # ein alter, nie bestätigter Plan (vor langer Zeit) bekommt die ⏱-Meldung nicht nachträglich
    runden.urteil(p, "zurueck", b, "palette", 1)
    e2 = runden.abschliessen(p)
    chat.schreiben(p, "ki", "Plan zur Runde 2", name="KI", antwort_auf=[e2["id"]],
                   zeit=_alt(runden.PLAN_FRIST_S + runden.PLAN_MELDUNG_BIS_S + 60))
    st = runden.plan_status(p)
    assert st["runde"] == 2 and st["auto_start"]
    assert runden.plan_ablauf_pruefen(p) == []


def test_rueckfrage_im_plan_wartet_auf_antwort(ws):
    from core.dienste import chat, runden
    p, b, _ids = _projekt()
    _ende, plan = _runde_mit_plan(p, b, frage=True)
    st = runden.plan_status(p, jetzt=time.time() + 3 * runden.PLAN_FRIST_S)
    assert st["status"] == "rueckfrage" and st["frage_offen"] and not st["darf_starten"] and st["frist"] is None
    assert runden.plan_ablauf_pruefen(p, jetzt=time.time() + 3 * runden.PLAN_FRIST_S) == []
    chat.schreiben(p, "timo", "Lieber 20 % größer", name="Timo", antwort_auf=[plan["id"]])
    st = runden.plan_status(p)
    assert st["status"] == "geantwortet" and st["darf_starten"] and "Antwort" in st["hinweis"]


def test_mcp_zeigt_plan_status(ws):
    from core.dienste import chat, runden
    p, b, _ids = _projekt()
    ende, plan = _runde_mit_plan(p, b)
    r, _ = _mcp("runde_lesen", projekt=p, bilder=False)
    assert r["plan"]["status"] == "wartet" and not r["plan"]["darf_starten"]
    assert "passt, los" in r["hinweis"] and r["plan"]["frist"] in r["hinweis"]
    o, _ = _mcp("chat_offen", projekt=p, bilder=False)
    assert o["plaene"][p]["status"] == "wartet" and "darf_starten" in o["plaene_hinweis"]
    w, _ = _mcp("chat_warten", projekt=p, timeout=0)
    assert w["plaene"][p]["plan"] == plan["id"]
    # Frist abgelaufen: wer vorbeikommt (chat_offen), schreibt die Meldung; die KI darf starten
    alt = _alt(runden.PLAN_FRIST_S + 30)
    chat.schreiben(p, "ki", "Plan neu", name="KI", antwort_auf=[ende["id"]], zeit=alt)
    o, _ = _mcp("chat_offen", projekt=p, bilder=False)
    assert o["plaene"][p]["darf_starten"] and o["plaene"][p]["auto_start"]
    assert any(m.get("plan_frist") == 1 for m in chat.alle(p))
    r, _ = _mcp("runde_lesen", projekt=p, bilder=False)
    assert r["plan"]["darf_starten"] and "du darfst starten" in r["hinweis"]
    assert "„✓ passt, los“ warten" in ende["text"]


def test_countdown_text():
    from app.ui.runden_leiste import countdown_text
    assert countdown_text(600) == "startet sonst in 10 min von selbst"
    assert countdown_text(95) == "startet sonst in 2 min von selbst"
    assert countdown_text(42) == "startet sonst in 42 s von selbst"
    assert countdown_text(-3) == "startet sonst in 0 s von selbst"


# ---------------------------------------------------------------------------------------------- Oberfläche
def test_entscheiden_grosser_fertig_knopf(fenster, ws):
    from app.ui import entscheidung
    from core.dienste import chat, runden
    p, b, _ids = _projekt()
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    warte(sek=0.2)
    assert not e.fertig_karte.isVisibleTo(e)
    meld = []
    entscheidung.ki_beauftragen(entscheidung.zu_ziel(k, b, "lieferwagen", 1), lambda t, ok=True: meld.append(t), "Scheiben klarer")
    warte(sek=0.2)
    assert not e.fertig_karte.isVisibleTo(e)                               # es wartet noch etwas
    entscheidung.verwerfen(entscheidung.zu_ziel(k, b, "palette", 1), lambda *a: True, lambda t, ok=True: meld.append(t))
    entscheidung.abnehmen(entscheidung.zu_ziel(k, b, "kleinwagen", 1), lambda *a: True, lambda t, ok=True: meld.append(t), 0)
    k.aktualisieren()
    e.neu()
    warte(sek=0.2)
    assert e.leer.isVisibleTo(e) and e.fertig_karte.isVisibleTo(e)
    assert e.fertig_karte.b_fertig.titel.text() == "🏁 Fertig – an die KI geben"
    assert e.fertig_karte.info.text() == "Die KI liest alle Wünsche, schreibt dir einen Plan und legt los."
    assert e.fertig_karte.titel.text() == "Alles entschieden – Runde 1 ist bereit"
    assert e.rundenleiste.isVisibleTo(e)                                   # die kleine Leiste bleibt
    _klick(e.fertig_karte.b_fertig)
    warte(sek=0.2)
    assert not runden.stand(p)["laeuft"]
    ende = [m for m in chat.alle(p) if m.get("runde_ende")]
    assert len(ende) == 1 and "(von Timo beendet)" in ende[0]["text"]
    assert not e.fertig_karte.isVisibleTo(e) and not e.rundenleiste.isVisibleTo(e)


def test_3d_alles_entschieden_zeigt_fertig_karte(fenster, ws):
    from app.ui import entscheidung
    from core.dienste import runden
    p, b, _ids = _projekt()
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    meld = []
    entscheidung.ki_beauftragen(entscheidung.zu_ziel(k, b, "lieferwagen", 1), lambda t, ok=True: meld.append(t), "Scheiben klarer")
    entscheidung.verwerfen(entscheidung.zu_ziel(k, b, "palette", 1), lambda *a: True, lambda t, ok=True: meld.append(t))
    k.aktualisieren()
    k.waehle(b, "kleinwagen", 1)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.2)
    assert not s.fertig_karte_sichtbar()
    s._abnehmen()
    warte(sek=0.2)
    assert s.fertig_karte_sichtbar() and s.fertig_karte.runde == 1
    _klick(s.fertig_karte.b_zurueck)                                       # „Modell wieder zeigen“
    warte(sek=0.1)
    assert not s.fertig_karte_sichtbar() and runden.stand(p)["laeuft"]
    s.fertig_karte.aktualisieren()                                         # bleibt für diese Runde weg
    assert not s.fertig_karte_sichtbar()
    s._fertig_weg = None
    s.fertig_karte.aktualisieren()
    assert s.fertig_karte_sichtbar()
    _klick(s.fertig_karte.b_fertig)
    warte(sek=0.2)
    assert not runden.stand(p)["laeuft"] and not s.fertig_karte_sichtbar()


def test_plan_hinweis_ton_countdown_und_knoepfe(fenster, ws):
    from app.ui import runden_leiste
    from core.dienste import runden
    p, b, _ids = _projekt()
    k = fenster.kontext
    k.setze_projekt(p)
    h = fenster.plan_hinweis
    h.aktualisieren()
    assert not h.isVisibleTo(fenster)
    _ende, plan = _runde_mit_plan(p, b)
    vor = len(runden_leiste.TOENE)
    h.aktualisieren()
    assert h.isVisibleTo(fenster) and h.titel.text() == "📋 Plan zur Runde 1 wartet auf dich"
    assert "startet sonst in 10 min von selbst" in h.countdown.text()
    assert len(runden_leiste.TOENE) == vor + 1                             # ein Ton beim Erscheinen …
    h.aktualisieren()
    assert len(runden_leiste.TOENE) == vor + 1                             # … nicht bei jeder Aktualisierung
    fenster.zeige("ansicht")
    warte(sek=0.1)
    assert h.isVisibleTo(fenster)                                          # egal welche Ansicht
    _klick(h.b_ansehen)
    warte(sek=0.3)
    chat_seite = fenster.seiten["chat"]
    assert fenster.aktuelle_ansicht() == "chat"
    assert any(bl.m.get("id") == plan["id"] for bl in chat_seite.panel.verlauf.blasen)
    _klick(h.b_ok)
    warte(sek=0.2)
    assert runden.plan_bestaetigt(p, 1) and not h.isVisibleTo(fenster)


def test_plan_hinweis_frist_um_und_wegklicken(fenster, ws):
    from core.dienste import chat, runden
    p, b, _ids = _projekt()
    k = fenster.kontext
    k.setze_projekt(p)
    h = fenster.plan_hinweis
    ende, _plan = _runde_mit_plan(p, b)
    h.aktualisieren()
    assert h.isVisibleTo(fenster)
    _klick(h.b_weg)
    assert not h.isVisibleTo(fenster)
    # neuer (überarbeiteter) Plan, schon über der Frist: kein Hinweis, die App schreibt die ⏱-Meldung
    chat.schreiben(p, "ki", "Plan überarbeitet", name="KI", antwort_auf=[ende["id"]], zeit=_alt(runden.PLAN_FRIST_S + 20))
    h.aktualisieren()
    assert not h.isVisibleTo(fenster)
    assert [m["text"] for m in chat.alle(p) if m.get("plan_frist")] == ["⏱ Plan zur Runde 1: keine Rückmeldung – KI startet"]


def test_rueckfrage_hinweis_ohne_countdown(fenster, ws):
    p, b, _ids = _projekt()
    fenster.kontext.setze_projekt(p)
    _runde_mit_plan(p, b, frage=True)
    h = fenster.plan_hinweis
    h.aktualisieren()
    assert h.isVisibleTo(fenster) and "Rückfrage" in h.titel.text() and "startet sonst" not in h.countdown.text()


def test_neue_dateien_ohne_private_pfade():
    wurzel = Path(__file__).resolve().parent.parent
    for rel in ("core/dienste/runden.py", "app/ui/runden_leiste.py", "tests/test_rs1.py"):
        text = (wurzel / rel).read_text(encoding="utf-8")
        for wort in ("/ho" + "me/", "/me" + "dia/", "@gm" + "ail", "Claude" + "projekte"):
            assert wort not in text, (rel, wort)
