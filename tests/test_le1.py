"""LE1: „Alles entschieden“ als schlanke Zeile; „👉 Braucht dich (n)“ nur, wenn Timo etwas tun muss (Eingang, offene
Rückfrage der KI, Plan wartet auf „passt, los“); Auftragstafel mit Filter „Nur was mich braucht“; Fußzeile „🖐️ Kneten“.
Nur neutrale Demodaten."""

from __future__ import annotations

from tests.test_gui import _klick, fenster, warte, ws  # noqa: F401
from tests.test_ui12 import _modell, _projekt


def _plan(p, b, modell, frage=False):
    """Runde abschließen und die KI den Plan dazu schreiben lassen (RS1)."""
    from core.dienste import chat, runden
    runden.urteil(p, "zurueck", b, modell, 1)
    ende = runden.abschliessen(p)
    return chat.schreiben(p, "ki", "Plan: Demo-Kiste – Deckel runder.", name="KI", antwort_auf=[ende["id"]], frage=frage)


def _auftraege(p, b):
    """Eingang (braucht Timo), Eingang in KI-Bearbeitung, zurück, in Arbeit, freigegeben."""
    from core.dienste import auftraege
    eins = auftraege.anlegen(p, {"titel": "Eins", "bereich": b, "weg": "ki"})
    zwei = auftraege.anlegen(p, {"titel": "Zwei", "bereich": b, "weg": "skript"})
    auftraege.bearbeitung_setzen(p, zwei["id"], "Demo-Sitzung", schritt="Grundform", nr=1, von=3)
    drei = auftraege.anlegen(p, {"titel": "Drei", "bereich": b, "weg": "ki"})
    auftraege.status_setzen(p, drei["id"], "zurueck", "bitte nachbessern")
    vier = auftraege.anlegen(p, {"titel": "Vier", "bereich": b, "weg": "ki"})
    auftraege.status_setzen(p, vier["id"], "freigegeben", "los")
    return eins, zwei, drei, vier


# ---------------------------------------------------------------------------------------------- Kern
def test_stand_zaehlt_nur_was_timo_braucht(ws):
    from app.ui import braucht_dich
    from core.dienste import chat
    p, b = _projekt()
    _modell(p, b, "kiste")
    assert braucht_dich.stand(p)["n"] == 0 and braucht_dich.stand(None)["ziele"] == []
    eins, _zwei, _drei, _vier = _auftraege(p, b)
    st = braucht_dich.stand(p)
    assert [a["id"] for a in st["auftraege"]] == [eins["id"]]                 # Eingang mit KI-Bearbeitung zählt nicht
    assert st["unterwegs"] == {"ki": 2, "kneten": 0, "freigegeben": 1}
    assert braucht_dich.unterwegs_zeile(st["unterwegs"]) == "Unterwegs: 2 bei der KI · 1 freigegeben"
    assert braucht_dich.unterwegs_zeile({"kneten": 2}) == "Unterwegs: 2 werden geknetet"
    assert braucht_dich.unterwegs_zeile({"kneten": 1}) == "Unterwegs: 1 wird geknetet"
    assert braucht_dich.unterwegs_zeile({}) == ""
    assert st["n"] == 1 and st["ziele"][0]["text"] == "📋 1 Auftrag prüfen / freigeben"
    # offene Rückfrage der KI + Plan, der auf „passt, los“ wartet
    frage = chat.schreiben(p, "ki", "Soll der Griff aus Holz sein?", name="KI", frage=True)
    plan = _plan(p, b, "kiste")
    st = braucht_dich.stand(p)
    assert st["n"] == 3 and [z["art"] for z in st["ziele"]] == ["auftraege", "plan", "frage"]
    assert st["ziele"][1]["mid"] == plan["id"] and "wartet auf „✓ passt, los“" in st["ziele"][1]["text"]
    assert st["ziele"][2] == {"art": "frage", "mid": frage["id"], "n": 1, "text": "❓ Rückfrage: Soll der Griff aus Holz sein?"}
    # Rückfrage beantwortet, Plan bestätigt → nur noch der Eingang
    from core.dienste import runden
    chat.schreiben(p, "timo", "Ja, Holz", name="Timo", antwort_auf=[frage["id"]])
    runden.plan_bestaetigen(p, plan)
    assert [z["art"] for z in braucht_dich.stand(p)["ziele"]] == ["auftraege"]


def test_plan_mit_rueckfrage_zaehlt_einmal(ws):
    from app.ui import braucht_dich
    p, b = _projekt()
    _modell(p, b, "kiste")
    plan = _plan(p, b, "kiste", frage=True)
    st = braucht_dich.stand(p)
    assert st["n"] == 1 and st["fragen"] == [] and st["ziele"][0]["mid"] == plan["id"]
    assert st["ziele"][0]["text"] == "📋 Plan zur Runde 1 wartet auf deine Antwort"


# ---------------------------------------------------------------------------------------------- Entscheiden
def test_leerzeile_schlank_und_knopf_nur_bei_bedarf(fenster, ws):
    from core.dienste import chat
    p, b = _projekt()
    _modell(p, b, "kiste")
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    fenster.resize(1400, 900)
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    warte(sek=0.2)
    leer = e.leer
    assert leer.isVisibleTo(e) and leer.titel.text() == "✓ Alles entschieden · 1 von 1"
    assert not leer.b_braucht.isVisibleTo(e) and not leer.unterwegs.isVisibleTo(e)     # nichts zu tun: kein Knopf
    assert leer.height() < 70 and not leer.zweizeilig() and leer.b_werkstatt.text() == "🖐️ Eigenes Bild kneten …"
    assert not hasattr(leer, "kneten_info") and not hasattr(leer, "b_auftraege")
    # nur eine Rückfrage → der Klick springt direkt in den Chat zur Nachricht
    frage = chat.schreiben(p, "ki", "Welche Farbe soll der Deckel haben?", name="KI", frage=True)
    leer.b_braucht.aktualisieren(p)
    assert leer.b_braucht.isVisibleTo(e) and leer.b_braucht.text() == "👉 Braucht dich (1)"
    gesprungen = []
    seite = fenster.seiten["chat"]
    alt = seite.zeige_nachricht
    seite.zeige_nachricht = lambda pr, mid: (gesprungen.append((pr, mid)), alt(pr, mid))[1]
    _klick(leer.b_braucht)
    assert fenster.aktuelle_ansicht() == "chat" and gesprungen == [(p, frage["id"])]
    # gemischt (Eingang + Rückfrage) → kleines Menü mit beiden Zielen
    _auftraege(p, b)
    k.aktualisieren()
    fenster.zeige("abnahme")
    warte(sek=0.2)
    assert leer.b_braucht.text() == "👉 Braucht dich (2)" and leer.unterwegs.text() == "Unterwegs: 2 bei der KI · 1 freigegeben"
    assert leer.height() < 100                                              # höchstens eine kleine Karte
    for w in (leer.b_braucht, leer.b_werkstatt):                             # nichts abgeschnitten, auch wenn's eng wird
        r = w.geometry().translated(w.parentWidget().mapTo(leer, w.parentWidget().rect().topLeft()))
        assert leer.rect().contains(r), (r, leer.rect())
    _klick(leer.b_braucht)
    m = leer.b_braucht.menue
    assert m is not None and [a.text() for a in m.actions()] == ["📋 1 Auftrag prüfen / freigeben",
                                                                  "❓ Rückfrage: Welche Farbe soll der Deckel haben?"]
    m.close()
    m.actions()[0].trigger()
    tafel = fenster.seiten["auftraege"]
    assert fenster.aktuelle_ansicht() == "auftraege" and tafel.nur_ich_an()
    fenster.zeige("abnahme")
    m.actions()[1].trigger()
    assert fenster.aktuelle_ansicht() == "chat" and gesprungen[-1] == (p, frage["id"])


# ---------------------------------------------------------------------------------------------- Auftragstafel
def test_tafel_filter_nur_was_mich_braucht(fenster, ws):
    p, b = _projekt()
    eins, zwei, drei, vier = _auftraege(p, b)
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    fenster.zeige("auftraege")
    t = fenster.seiten["auftraege"]
    warte(sek=0.2)
    assert not t.nur_ich_an() and t.nur_ich.isVisibleTo(t) and t.nur_ich.knoepfe[1].text() == "👉 Nur was mich braucht (1)"
    assert set(t._karten) == {eins["id"], zwei["id"], drei["id"], vier["id"]}
    assert all(sp.isVisibleTo(t) for sp in t.spaltenwidgets)
    _klick(t.nur_ich.knoepfe[1])                                             # sichtbarer Schalter oben
    assert t.nur_ich_an() and set(t._karten) == {eins["id"]} and t.gewaehlt == eins["id"]
    sichtbar = [sp.ziel for sp in t.spaltenwidgets if sp.isVisibleTo(t)]
    assert sichtbar == ["eingang", "abnahme"] and t.hinweis.text().startswith("Nur was dich braucht")
    _klick(t.nur_ich.knoepfe[0])                                             # zurück zu „Alle“
    assert not t.nur_ich_an() and len(t._karten) == 4 and all(sp.isVisibleTo(t) for sp in t.spaltenwidgets)
    t.setze_nur_ich(True)
    assert t.nur_ich.index() == 1 and set(t._karten) == {eins["id"]}


# ---------------------------------------------------------------------------------------------- 3D und Fußzeile
def test_3d_alles_entschieden_mit_braucht_dich(fenster, ws):
    from core.dienste import chat
    p, b = _projekt()
    m = _modell(p, b, "kiste")
    chat.schreiben(p, "ki", "Soll die Kiste Griffe bekommen?", name="KI", frage=True)
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    k.waehle(b, m, 1)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s._wl_hinweis = ("Alles entschieden 🎉", (k.bereich, k.modell, k.version))
    s._warteleiste()
    assert s.wl_uebersicht is not None and s.wl_braucht is not None
    assert s.wl_braucht.isVisibleTo(s) and s.wl_braucht.text() == "👉 Braucht dich (1)"


def test_fusszeile_heisst_kneten(fenster, ws):
    fenster._fusszeile()
    assert fenster.f_titel.text() == "🖐️ Kneten:" and fenster.f_job.text() == "nichts in Arbeit"
    assert "zieh ein Bild" not in fenster.f_job.text() and "Bild ins Fenster" in fenster.f_job.toolTip()


def test_keine_privaten_pfade():
    from pathlib import Path
    for f in (Path(__file__), Path(__file__).parents[1] / "app" / "ui" / "braucht_dich.py"):
        text = f.read_text(encoding="utf-8")
        assert all(f"/{x}/" not in text for x in ("home", "media"))
