"""PK1: Aufträge/Modelle parken. Timo legt einen Auftrag (und damit sein Modell) in der Auftragstafel in die Spalte
„🅿️ Geparkt“: Er wartet weder auf Timo noch auf die KI, kommt in keine Warteschlange, Runde oder Arbeitsliste, bis Timo
ihn zurückholt. Der Status bleibt (z. B. „vorab“). Nur neutrale Demodaten (Temp-Werkstatt, Würfel-GLB)."""

from __future__ import annotations

import json

import pytest

from tests.test_gui import fenster, warte, ws  # noqa: F401
from tests.test_ui12 import _modell, _projekt


def _fall(status="abnahme", weg="skript", name="kiste"):
    """Projekt mit Modell (v1 wartet) und einem Auftrag im Status ``status``."""
    from core.dienste import auftraege
    pid, b = _projekt()
    m = _modell(pid, b, name, status="abnahme")
    a = auftraege.anlegen(pid, {"titel": name.capitalize(), "bereich": b, "modell": m, "weg": weg})
    if status != "eingang":
        auftraege.status_setzen(pid, a["id"], status, "Testdaten")
    return pid, b, m, a["id"]


def _mcp(name, **args):
    import mcp_server
    r = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": name, "arguments": args}})["result"]
    return r


def _mcp_ok(name, **args):
    r = _mcp(name, **args)
    assert not r.get("isError"), r
    return json.loads(r["content"][0]["text"])


# ---------------------------------------------------------------------------------------------- Kern
def test_parken_und_ausparken_kern(ws):
    from core.dienste import auftraege, chat
    pid, b, m, aid = _fall("zurueck")
    auftraege.bearbeitung_setzen(pid, aid, "W1", schritt="Grundform", nr=1, von=3)
    a = auftraege.parken(pid, aid, "vorab ans Spiel geliefert")
    assert a["status"] == "zurueck" and a["geparkt"]["vorher_status"] == "zurueck"
    assert a["geparkt"]["grund"] == "vorab ans Spiel geliefert" and "bearbeitung" not in a      # Bearbeitung ausgetragen
    assert a["verlauf"][-1]["parken"] == "geparkt" and a["verlauf"][-1]["hinweis"] is True
    assert auftraege.parken(pid, aid)["geparkt"] == a["geparkt"]                                 # zweimal = einmal
    assert auftraege.modell_geparkt(pid, b, m)["id"] == aid and auftraege.modell_geparkt(pid, None, m)["id"] == aid
    assert list(auftraege.geparkte_modelle(pid)) == [(b, m)]
    texte = [x["text"] for x in chat.lesen(pid)]
    assert any(t.startswith("🅿️ Geparkt – Kiste\nvorab ans Spiel geliefert") and "Nicht bearbeiten" in t for t in texte)
    a = auftraege.ausparken(pid, aid)
    assert "geparkt" not in a and a["status"] == "zurueck" and a["verlauf"][-1]["parken"] == "ausgeparkt"
    assert chat.lesen(pid)[-1]["text"] == "▶ Wieder aufgenommen – Kiste"
    assert auftraege.modell_geparkt(pid, b, m) is None
    # nur offene Aufträge; Abschließen parkt von selbst aus
    auftraege.parken(pid, aid)
    auftraege.status_setzen(pid, aid, "verworfen", "weg")
    assert not auftraege.ist_geparkt(auftraege.lade(pid, aid))
    with pytest.raises(ValueError):
        auftraege.parken(pid, aid)


def test_geparkt_in_keiner_warteschlange(ws):
    from app.ui import braucht_dich
    from core.dienste import auftraege, nachtbetrieb
    pid, b, m, aid = _fall("zurueck")
    frei = auftraege.anlegen(pid, {"titel": "Frei", "bereich": b, "modell": "frei", "weg": "ki"})
    auftraege.status_setzen(pid, frei["id"], "freigegeben")
    warte_auf = auftraege.anlegen(pid, {"titel": "Urteil", "bereich": b, "modell": "urteil", "weg": "skript"})
    auftraege.status_setzen(pid, warte_auf["id"], "abnahme")
    assert {e["id"] for e in auftraege.ki_warteschlange([pid])["als_naechstes"]} == {aid}
    assert len(braucht_dich.stand(pid)["auftraege"]) == 1
    assert [f["auftrag"] for f in nachtbetrieb._freigaben_von_platte()] == [frei["id"]]
    for x in (aid, frei["id"], warte_auf["id"]):
        auftraege.parken(pid, x)
    assert auftraege.ki_warteschlange([pid]) == {"in_arbeit": [], "als_naechstes": []}
    st = braucht_dich.stand(pid)
    assert st["n"] == 0 and st["unterwegs"]["geparkt"] == 3
    assert "🅿️ 3 geparkt" in braucht_dich.unterwegs_zeile(st["unterwegs"])
    assert nachtbetrieb._freigaben_von_platte() == []


def test_runde_ohne_geparkte(ws):
    from core.dienste import auftraege, chat, runden
    pid, b, m, aid = _fall("zurueck")
    pid2_m = _modell(pid, b, "fass", status="abnahme")
    auftraege.anlegen(pid, {"titel": "Fass", "bereich": b, "modell": pid2_m, "weg": "skript"})
    auftraege.parken(pid, aid)
    runden.urteil(pid, "zurueck", b, m, 1, aid, "Kiste")
    chat.schreiben(pid, "timo", "Deckel runder", name="Timo", bezug={"bereich": b, "modell": m, "version": 1},
                   art="wunsch", braucht_antwort=True)
    runden.urteil(pid, "zurueck", b, pid2_m, 1, "", "Fass")
    msg = runden.abschliessen(pid)
    assert msg["runde_modelle"] == [pid2_m]
    zeile = next(z for z in msg["text"].splitlines() if z.startswith("↩ Kiste"))
    assert zeile.endswith("🅿️ geparkt, nicht bearbeiten")
    r = runden.lesen(pid)
    assert [x["modell"] for x in r["modelle"]] == [pid2_m]
    assert [x["modell"] for x in r["geparkt"]] == [m] and "nicht bearbeiten" in r["geparkt_hinweis"]


def test_runde_nur_geparkt_weckt_die_ki_nicht(ws):
    from core.dienste import auftraege, runden
    pid, b, m, aid = _fall("zurueck")
    auftraege.parken(pid, aid)
    runden.urteil(pid, "zurueck", b, m, 1, aid, "Kiste")
    msg = runden.abschliessen(pid)
    assert not msg.get("runde_modelle") and not msg.get("braucht_antwort")


def test_mcp_markiert_geparkt_und_kann_nicht_parken(ws):
    import mcp_server
    from core.dienste import auftraege, chat
    pid, b, m, aid = _fall("zurueck")
    chat.schreiben(pid, "timo", "Deckel runder", name="Timo", bezug={"bereich": b, "modell": m, "version": 1},
                   art="wunsch", braucht_antwort=True)
    assert [x["text"] for x in _mcp_ok("chat_offen", projekt=pid, bilder=False)[pid]["an_ki"]] == ["Testdaten", "Deckel runder"]
    auftraege.parken(pid, aid, "später")
    o = _mcp_ok("chat_offen", projekt=pid, bilder=False)
    assert pid not in o or not o[pid]["an_ki"]
    assert o["geparkt"][0]["auftrag"] == aid and o["geparkt"][0]["grund"] == "später"
    assert "nicht bearbeiten" in o["geparkt"][0]["bearbeiten"] and "nur Timo" in o["geparkt_hinweis"]
    assert [x["text"] for x in o["geparkt_nachrichten"]] == ["Testdaten", "Deckel runder"]
    liste = _mcp_ok("auftraege", projekt=pid)
    assert liste[0]["geparkt"]["grund"] == "später" and liste[0]["bearbeiten"].startswith("geparkt – nicht bearbeiten")
    baum = _mcp_ok("projekt_baum", projekt=pid)
    assert [mo.get("geparkt", "") for be in baum["bereiche"] for mo in be["modelle"]][0].startswith("geparkt")
    for name, args in (("auftrag_freigeben", {"projekt": pid, "auftrag_id": aid}),
                       ("auftrag_bearbeitung", {"projekt": pid, "auftrag_id": aid, "wer": "W1"})):
        r = _mcp(name, **args)
        assert r.get("isError") and "geparkt" in r["content"][0]["text"]
    assert auftraege.lade(pid, aid)["status"] == "zurueck" and "bearbeitung" not in auftraege.lade(pid, aid)
    assert "Geparkt" in mcp_server.INSTRUCTIONS
    namen = [t[0] for t in mcp_server.TOOLS]
    assert not [n for n in namen if "park" in n]                       # Parken/Zurückholen nur Timo


# ---------------------------------------------------------------------------------------------- Oberfläche
def test_entscheiden_ohne_geparkte_mit_gruppe(fenster, ws):
    from app.ui import entscheidung
    from core.dienste import auftraege
    pid, b, m, aid = _fall("abnahme")
    m2 = _modell(pid, b, "fass", status="abnahme")
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    assert {v["modell"] for v in entscheidung.wartende_versionen(k)} == {m, m2}
    auftraege.parken(pid, aid)
    k.aktualisieren()
    assert [v["modell"] for v in entscheidung.wartende_versionen(k)] == [m2]
    assert entscheidung.fortschritt(k) == (0, 1)
    assert fenster.nav["abnahme"].zahl == 1
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    e.neu()
    assert [v["modell"] for v in e._wartend] == [m2]
    assert e.b_geparkt.isVisibleTo(e) and e.b_geparkt.text() == "▸ 🅿️ Geparkt (1)"
    assert not e.geparkt_box.isVisibleTo(e)                                       # eingeklappt
    e._geparkt_umschalten()
    assert e.geparkt_box.isVisibleTo(e) and e.b_geparkt.text() == "▾ 🅿️ Geparkt (1)"
    assert [c.objectName() for c in e._geparkt_kacheln] == ["kachel_geparkt"]
    e.waehle(b, m)                                                                 # auswählbar (Vorschau)
    assert e._gewaehlt == (b, m)
    assert e.ausparken(e._geparkt[0])
    warte(sek=0.2)
    e.neu()
    assert not auftraege.ist_geparkt(auftraege.lade(pid, aid)) and not e.b_geparkt.isVisibleTo(e)
    assert {v["modell"] for v in e._wartend} == {m, m2}


def test_tafel_spalte_geparkt_ziehen_und_menue(fenster, ws):
    from PySide6.QtWidgets import QLabel
    from app.ui.ansicht_auftraege import SPALTEN, darf_ablegen
    from core.dienste import auftraege
    pid, b, m, aid = _fall("vorab")
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    fenster.zeige("auftraege")
    t = fenster.seiten["auftraege"]
    t.neu()
    ziele = [s_[1] for s_ in SPALTEN]
    assert ziele.index("geparkt") == ziele.index("abnahme") + 1 == ziele.index("bereitgestellt") - 1
    gp = t.spaltenwidgets[ziele.index("geparkt")]
    bereit = t.spaltenwidgets[ziele.index("bereitgestellt")]
    assert gp.kopf.text().startswith("🅿️") and t._karten[aid] in bereit.findChildren(type(t._karten[aid]))
    # Ablegeregeln: Offenes darf hinein, Geparktes zurück in seine Spalte bzw. wohin der Status wechseln darf
    assert darf_ablegen("vorab", "geparkt") and darf_ablegen("abnahme", "geparkt") and not darf_ablegen("verworfen", "geparkt")
    assert darf_ablegen("geparkt:vorab", "bereitgestellt", ("vorab", "bereitgestellt"))
    assert darf_ablegen("geparkt:abnahme", "zurueck", ("zurueck",)) and not darf_ablegen("geparkt:abnahme", "geparkt")
    assert not darf_ablegen("geparkt:abnahme", "freigegeben", ("freigegeben",))
    # in „Geparkt“ ziehen = parken (Status bleibt)
    assert t.verschiebe(aid, "geparkt")
    t.neu()
    a = auftraege.lade(pid, aid)
    assert a["status"] == "vorab" and a["geparkt"]["vorher_status"] == "vorab"
    karte = t._karten[aid]
    assert karte in gp.findChildren(type(karte)) and karte not in bereit.findChildren(type(karte))
    assert gp.zahl.text() == "1" and karte.status == "geparkt:vorab"
    assert karte.findChild(QLabel, "karte_geparkt").text().endswith("war: vorab geliefert")
    assert gp.findChild(QLabel, "gruppe_vorab") is None                          # keine Vorab-Gruppe in „Geparkt“
    assert "geparkt" in t.d_status.text()
    texte = [x.text() for x in t.menue_fuer(a).actions() if x.text()]
    assert "▶ Weiterarbeiten" in texte and "▶ Freigeben" not in texte
    # herausziehen in die eigene Spalte = weiterarbeiten
    assert t.verschiebe(aid, "bereitgestellt")
    t.neu()
    a = auftraege.lade(pid, aid)
    assert "geparkt" not in a and a["status"] == "vorab"
    assert "🅿️ Parken (zur Seite legen)" in [x.text() for x in t.menue_fuer(a).actions()]
    # über das Menü parken, dann in „Bei der KI“ ziehen: ausparken + nachbessern
    auftraege.status_setzen(pid, aid, "abnahme", "v2 fertig")
    k.aktualisieren()
    assert t.parken(aid)
    assert t.verschiebe(aid, "zurueck")
    a = auftraege.lade(pid, aid)
    assert "geparkt" not in a and a["status"] == "zurueck"


@pytest.mark.parametrize("breite", [1500, 1184])
def test_tafel_passt_bei_schmalem_fenster(fenster, ws, breite):
    """Sieben Spalten: nichts wird unbemerkt abgeschnitten – leere Spalten klappen ein, sonst scrollt die Tafel."""
    from core.dienste import auftraege
    pid, b, m, aid = _fall("abnahme")
    auftraege.anlegen(pid, {"titel": "Neu", "bereich": b, "weg": "ki"})
    fenster.resize(breite, 800)
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    fenster.zeige("auftraege")
    t = fenster.seiten["auftraege"]
    t.neu()
    warte(sek=0.3)
    vp = t.tafel_scroll.viewport()
    rechts = max(sp.geometry().right() for sp in t.spaltenwidgets if sp.isVisible())
    passt = rechts <= vp.width() + 1
    assert passt or t.tafel_scroll.horizontalScrollBar().isVisible()
    for sp in t.spaltenwidgets:
        if sp.zahl.text() != "0":
            assert not sp.eingeklappt and sp.width() >= 150
    if breite == 1184:
        assert any(sp.eingeklappt for sp in t.spaltenwidgets)


def test_wuensche_zu_geparktem_modell_fragen_nach(fenster, ws, monkeypatch):
    from app.ui import entscheidung
    from core.dienste import auftraege
    pid, b, m, aid = _fall("abnahme")
    assert entscheidung.geparkt_rueckfrage(pid, b, m)                            # nicht geparkt: ohne Frage
    auftraege.parken(pid, aid)
    gefragt = []
    monkeypatch.setattr(entscheidung, "GEPARKT_FRAGE", lambda a: gefragt.append(a["id"]) or None)
    assert not entscheidung.geparkt_rueckfrage(pid, b, m) and gefragt == [aid]  # Abbrechen
    monkeypatch.setattr(entscheidung, "GEPARKT_FRAGE", lambda a: "behalten")
    assert entscheidung.geparkt_rueckfrage(pid, b, m) and auftraege.ist_geparkt(auftraege.lade(pid, aid))
    monkeypatch.setattr(entscheidung, "GEPARKT_FRAGE", lambda a: "aus")
    assert entscheidung.geparkt_rueckfrage(pid, b, m) and not auftraege.ist_geparkt(auftraege.lade(pid, aid))
    # Nachbessern per KI bricht bei „Abbrechen“ ab, ohne etwas zu ändern
    auftraege.parken(pid, aid)
    monkeypatch.setattr(entscheidung, "GEPARKT_FRAGE", lambda a: None)
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    k.waehle(b, m, 1)
    assert not entscheidung.ki_beauftragen(k, lambda *x: None, "Deckel runder")
    assert auftraege.lade(pid, aid)["status"] == "abnahme"


def test_projektbaum_zeigt_geparkt(fenster, ws):
    from app.ui.projektbaum import _Name
    from core.dienste import auftraege
    pid, b, m, aid = _fall("abnahme")
    auftraege.parken(pid, aid)
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    fenster.baum.neu()
    texte = [w.text() for w in fenster.baum.findChildren(_Name)]
    assert any(x.startswith("🅿️ geparkt") for x in texte)


def test_keine_privaten_pfade():
    from pathlib import Path
    text = Path(__file__).read_text(encoding="utf-8")
    assert all(f"/{x}/" not in text for x in ("home", "media"))
