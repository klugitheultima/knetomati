"""RU1: Bewertungsrunden – Urteile in einem Rutsch, „Runde fertig – an die KI“, Ablauf nach Pause, MCP runde_lesen mit
Querbezügen, runde_laeuft in chat_offen/chat_warten, „📋 Plan zur Runde“ im Chat. Nur neutrale Demodaten."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from tests.test_gui import _klick, fenster, glb_wuerfel, png, warte, ws  # noqa: F401


def _mcp(name, **a):
    import mcp_server
    r = mcp_server.call_tool(name, a)
    assert not r.get("isError"), r
    return json.loads(r["content"][0]["text"]), r


def _projekt():
    """Projekt mit drei Modellen (je v1 mit Vorschau) und einem Auftrag je Modell im Status „abnahme“."""
    from core.dienste import auftraege, projekte, versionen
    p = projekte.anlegen("Demo", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Fahrzeuge")
    ids = {}
    for name in ("Kleinwagen", "Lieferwagen", "Palette"):
        m = projekte.modell_anlegen(p, b, name)
        n, vd = projekte.neue_version(p, b, m)
        glb_wuerfel(vd / "modell.glb")
        (vd / "vorschau").mkdir(exist_ok=True)
        png(vd / "vorschau" / "ansicht_0.png")
        versionen.manifest_schreiben(vd, {"modell": m, "version": n, "quelle": "ki", "dreiecke": 12, "masse_m": [1, 1, 1],
                                          "materialien": [], "parameter": {}, "lizenz": {"art": "eigen", "hinweise": []},
                                          "status": "abnahme"})
        a = auftraege.anlegen(p, {"titel": f"{name} Typ A", "bereich": b, "modell": m, "weg": "ki"})
        auftraege.status_setzen(p, a["id"], "abnahme")
        ids[m] = a["id"]
    return p, b, ids


# ---------------------------------------------------------------------------------------------- Kern
def test_runde_startet_zaehlt_und_endet_per_knopf(ws):
    from core.dienste import chat, runden
    p, b, _ids = _projekt()
    assert runden.stand(p) == {"laeuft": False}
    assert runden.lebenszeichen(p) is None                          # ohne Runde: Lebenszeichen startet keine
    assert chat.schreiben(p, "timo", "Hallo", name="Timo").get("runde") is None
    vorab = chat.schreiben(p, "timo", "Nur so", name="Timo", art="wunsch", bezug={"bereich": b, "modell": "palette"})
    assert vorab.get("runde") is None                              # ein Chat-Wunsch allein startet keine Runde
    assert runden.lebenszeichen(p, starten=True) == 1               # „Nachbessern“ (wuensche_in_chat) startet sie
    w = chat.schreiben(p, "timo", "Scheiben heller", name="Timo", art="wunsch", bezug={"bereich": b, "modell": "lieferwagen"})
    assert w["runde"] == 1
    assert runden.urteil(p, "zurueck", b, "lieferwagen", 1, None, "Lieferwagen") == 1
    assert runden.urteil(p, "zurueck", b, "kleinwagen", 1) == 1
    assert runden.urteil(p, "abgenommen", b, "kleinwagen", 1) == 1  # umentschieden: das letzte Urteil je Modell zählt
    runden.urteil(p, "verworfen", b, "palette", 1)
    st = runden.stand(p)
    assert st["laeuft"] and st["runde"] == 1 and st["wuensche"] == 1 and 0 < st["rest_s"] <= runden.PAUSE_S
    assert st["zahlen"] == {"rueckgabe": 1, "abnahme": 1, "verworfen": 1}
    assert st["text"] == "1 Rückgabe, 1 Abnahme, 1 verworfen"
    assert chat.schreiben(p, "timo", "noch was", name="Timo")["runde"] == 1      # Nachricht während der Runde: markiert
    m = runden.abschliessen(p, "knopf")
    assert m["von"] == "system" and m["runde_ende"] and m["runde"] == 1 and m["braucht_antwort"]
    assert m["runde_modelle"] == ["kleinwagen", "lieferwagen", "palette"]
    assert m["text"].startswith("🏁 Runde 1 abgeschlossen: 1 Rückgabe, 1 Abnahme, 1 verworfen · 1 Wunsch (von Timo beendet)")
    assert "↩ Lieferwagen v1 – an die KI zurück (1 Wunsch)" in m["text"] and "✓ kleinwagen v1 – abgenommen" in m["text"]
    assert runden.abschliessen(p) is None and runden.stand(p) == {"laeuft": False}
    offen = [x["id"] for x in chat.offen(p)["an_ki"]]
    assert w["id"] in offen and offen[-1] == m["id"]               # der Abschluss wartet auf den Plan
    assert chat.ist_gelesen(m, chat.lesestand(p))                  # Timos eigene Runde ist für ihn nicht „neu“
    ende = [e for e in runden.ereignisse(p) if e["art"] == "ende"]
    assert ende[0]["grund"] == "knopf" and ende[0]["nachricht"] == m["id"]
    # nächste Bewertung: neue Runde
    assert runden.urteil(p, "abgenommen", b, "palette", 1) == 2
    assert runden.stand(p)["runde"] == 2
    # nur Abnahmen: Abschluss ist nur zur Info (keine Antwort nötig)
    m2 = runden.abschliessen(p)
    assert not m2.get("braucht_antwort") and "KI:" not in m2["text"]
    with pytest.raises(ValueError):
        runden.urteil(p, "quatsch", b, "palette")


def test_runde_endet_nach_pause_und_lebenszeichen_verlaengern(ws, monkeypatch):
    from core.dienste import chat, runden, versionen, projekte
    p, b, _ids = _projekt()
    runden.urteil(p, "zurueck", b, "kleinwagen", 1)
    jetzt = time.time()
    assert runden.ablauf_pruefen(p, jetzt=jetzt + 60) == []         # noch in der Pause
    assert not runden.stand(p, jetzt=jetzt + runden.PAUSE_S + 5)["laeuft"]   # abgelaufen = läuft nicht mehr (auch ungeschlossen)
    # Markieren in 3D hält die Runde offen (startet aber keine)
    vd = projekte.version_pfad(p, b, "lieferwagen", 1)
    vor = len(runden.ereignisse(p))
    versionen.markierung_hinzu(vd, "Spiegel fehlt", [0, 1, 0])
    assert [e["art"] for e in runden.ereignisse(p)[vor:]] == ["aktiv"]
    out = runden.ablauf_pruefen(None, jetzt=jetzt + runden.PAUSE_S + 5)   # ohne Projekt: alle Projekte
    assert len(out) == 1 and "(nach 5 min Pause)" in out[0]["text"]
    assert runden.ablauf_pruefen(p, jetzt=jetzt + runden.PAUSE_S + 5) == []   # nie doppelt
    assert sum(1 for m in chat.alle(p) if m.get("runde_ende")) == 1
    vor = len(runden.ereignisse(p))
    versionen.markierung_hinzu(vd, "noch ein Spiegel", [0, 1, 0])
    assert len(runden.ereignisse(p)) == vor                         # keine Runde: Markieren startet keine
    # abgelaufene Runde wird beim nächsten Urteil zuerst abgeschlossen, das Urteil startet eine neue
    monkeypatch.setattr(runden, "PAUSE_S", 0)
    runden.lebenszeichen(p, starten=True)
    assert runden.urteil(p, "abgenommen", b, "palette", 1) == 3
    assert sum(1 for m in chat.alle(p) if m.get("runde_ende")) == 2


def test_querbezuege_titel_matching():
    from core.dienste import runden
    kand = [{"modell": "kleinwagen", "bereich": "f", "name": "Kleinwagen", "namen": ["kleinwagen", "Kleinwagen", "Kleinwagen Typ A"]},
            {"modell": "lieferwagen", "bereich": "f", "name": "Lieferwagen", "namen": ["lieferwagen", "Lieferwagen"]},
            {"modell": "palette", "bereich": "f", "name": "Palette", "namen": ["palette", "Palette"]},
            {"modell": "kiste_gross", "bereich": "f", "name": "Kiste groß", "namen": ["kiste_gross", "Kiste groß"]},
            {"modell": "rot", "bereich": "f", "name": "Rot", "namen": ["rot"]}]
    q = runden.querbezuege("Scheiben durchsichtiger, wie beim Kleinwagen v2!", kand, ohne="lieferwagen")
    assert [(x["modell"], x["art"], x.get("version")) for x in q] == [("kleinwagen", "name", 2)]
    q = runden.querbezuege("Holz wie bei den Paletten", kand)
    assert [x["modell"] for x in q] == ["palette"] and q[0]["treffer"] == "paletten"
    q = runden.querbezuege("Die Holzkisten sollen heller werden", kand)       # Wortende eines Titelworts
    assert [(x["modell"], x["art"]) for x in q] == [("kiste_gross", "wort")]
    assert runden.querbezuege("Rot wie die Feuerwehr, alles größer", kand) == []   # Allerweltswörter/zu kurz: kein Treffer
    assert runden.querbezuege("Lieferwagen etwas breiter", kand, ohne="lieferwagen") == []   # eigenes Modell zählt nicht
    q = runden.querbezuege("Räder wie Kleinwagen und Lieferwagen", kand)
    assert {x["modell"] for x in q} == {"kleinwagen", "lieferwagen"}


# ---------------------------------------------------------------------------------------------- MCP
def test_mcp_runde_lesen_offen_und_warten(ws, monkeypatch):
    from core.dienste import chat, projekte, runden, versionen
    p, b, ids = _projekt()
    leer, _r = _mcp("runde_lesen", projekt=p)
    assert leer["runde"] is None
    # Timo: Markierung am Lieferwagen mit Bild, Bezug auf den Kleinwagen; der Kleinwagen hat eigene Chat-Vorgeschichte
    chat.schreiben(p, "ki", "Kleinwagen v1: Scheiben aus Glasmaterial 40 % Deckkraft.", bezug={"bereich": b, "modell": "kleinwagen"})
    vd = projekte.version_pfad(p, b, "lieferwagen", 1)
    mk = versionen.markierung_hinzu(vd, "Scheiben wie beim Kleinwagen", [0, 1, 0], arten=["oberflaeche"])
    runden.urteil(p, "zurueck", b, "lieferwagen", 1, ids["lieferwagen"], "Lieferwagen")
    w = chat.schreiben(p, "timo", "Scheiben wie beim Kleinwagen", name="Timo", art="wunsch", arten=["oberflaeche"],
                       bilder=[vd / "vorschau" / "ansicht_0.png"],
                       bezug={"bereich": b, "modell": "lieferwagen", "version": 1, "markierung": mk["nr"],
                              "auftrag": ids["lieferwagen"]})
    frei = chat.schreiben(p, "timo", "Holz aller Kisten wie die Palette", name="Timo")
    # läuft: chat_offen und chat_warten kennzeichnen das
    o, _r = _mcp("chat_offen", projekt=p, bilder=False)
    assert o["runde_laeuft"] is True and o["runden"][p]["runde"] == 1 and "noch nicht bauen" in o["runden_hinweis"].lower()
    wt, _r = _mcp("chat_warten", projekt=p, timeout=0.1, seit={p: chat.letzte_nr(p)})
    assert wt["timeout"] and wt["runde_laeuft"] is True and wt["runden"][p]["text"] == "1 Rückgabe"
    r, _r = _mcp("runde_lesen", projekt=p, bilder=False)
    assert r["laeuft"] and "läuft noch" in r["hinweis"]
    # abschließen → runde_lesen liefert alles für den Plan
    m = runden.abschliessen(p)
    r, roh = _mcp("runde_lesen", projekt=p)
    assert not r["laeuft"] and r["abschluss_nachricht"] == m["id"] and r["grund"] == "knopf"
    assert r["zahlen"]["rueckgabe"] == 1
    lw = next(x for x in r["modelle"] if x["modell"] == "lieferwagen")
    assert lw["urteil"]["urteil"] == "zurueck" and lw["urteil"]["auftrag"] == ids["lieferwagen"]
    wu = lw["wuensche"][0]
    assert wu["id"] == w["id"] and wu["kategorie"] == ["oberflaeche"] and wu["version"] == 1
    assert wu["auftrag"] == ids["lieferwagen"] and wu["markierung"]["text"] == "Scheiben wie beim Kleinwagen"
    assert wu["markierung"]["punkt"] == [0.0, 1.0, 0.0] and Path(wu["bilder_pfade"][0]).is_file()
    assert [q["modell"] for q in lw["querbezuege"]] == ["kleinwagen"]
    assert r["nachrichten_ohne_modell"][0]["id"] == frei["id"]
    assert {q["modell"] for q in r["querbezuege"]} == {"kleinwagen", "palette"}
    assert "Glasmaterial" in r["bezugs_chats"]["kleinwagen"][-1]["text"]
    assert any(t.get("type") == "image" for t in roh["content"])          # Bild der Markierung kommt mit
    assert "Plan zur Runde" in r["hinweis"]
    o, _r = _mcp("chat_offen", projekt=p, bilder=False)
    assert "runde_laeuft" not in o and m["id"] in [x["id"] for x in o[p]["an_ki"]]
    wt, _r = _mcp("chat_warten", projekt=p, timeout=0.1, seit={p: chat.letzte_nr(p)})
    assert wt["runde_laeuft"] is False
    with pytest.raises(AssertionError):
        _mcp("runde_lesen", projekt=p, runde=7)
    # Werkzeugliste
    import mcp_server
    assert any(t["name"] == "runde_lesen" and t["annotations"]["readOnlyHint"] for t in mcp_server.tools())


def test_warten_wacht_bei_ablauf_der_runde_auf(ws, monkeypatch):
    from core.dienste import chat, runden
    p, b, _ids = _projekt()
    runden.urteil(p, "zurueck", b, "palette", 1)
    monkeypatch.setattr(runden, "PAUSE_S", 1)
    t0 = time.monotonic()
    erg = chat.warten([p], timeout=8, pruefen=lambda: runden.ablauf_pruefen(p), pruefen_s=0.2)
    assert not erg["timeout"] and time.monotonic() - t0 < 6
    assert erg["neu"][0]["runde_ende"] and erg["neu"][0]["runde"] == 1


def test_plan_zur_runde_und_bestaetigung(ws):
    from core.dienste import chat, runden
    p, b, _ids = _projekt()
    runden.urteil(p, "zurueck", b, "kleinwagen", 1)
    chat.schreiben(p, "timo", "Räder größer", name="Timo", art="wunsch", bezug={"bereich": b, "modell": "kleinwagen"})
    m = runden.abschliessen(p)
    plan = chat.schreiben(p, "ki", "Plan: Kleinwagen – Räder 10 % größer.\nQuerbezüge: keine.", name="KI", antwort_auf=[m["id"]])
    assert plan["plan_runde"] == 1 and plan["runde_modelle"] == ["kleinwagen"]
    assert m["id"] not in [x["id"] for x in chat.offen(p)["an_ki"]]
    # Rundenabschluss und Plan stehen auch in der Modell-Leiste jedes Modells der Runde
    ids = [x["id"] for x in chat.lesen(p, filt={"modell": "kleinwagen"})]
    assert m["id"] in ids and plan["id"] in ids
    assert plan["id"] not in [x["id"] for x in chat.lesen(p, filt={"modell": "palette"})]
    andere = chat.schreiben(p, "ki", "Antwort auf etwas anderes", antwort_auf=["gibt-es-nicht"])
    assert "plan_runde" not in andere
    assert not runden.plan_bestaetigt(p, 1)
    ok = runden.plan_bestaetigen(p, plan)
    assert ok["von"] == "timo" and ok["antwort_auf"] == [plan["id"]] and ok["plan_ok"] == 1 and "runde" not in ok
    assert runden.plan_bestaetigt(p, 1) and runden.plan_bestaetigen(p, plan) is None
    assert ok["id"] not in [x["id"] for x in chat.offen(p)["an_ki"]]      # optional: wartet nicht auf eine Antwort


# ---------------------------------------------------------------------------------------------- Oberfläche
def test_entscheiden_leiste_und_runde_fertig(fenster, ws):
    from app.ui import entscheidung
    from core.dienste import chat, runden
    p, b, _ids = _projekt()
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    warte(sek=0.2)
    assert not e.rundenleiste.isVisibleTo(e)
    meld = []
    z = entscheidung.zu_ziel(k, b, "lieferwagen", 1)
    assert entscheidung.ki_beauftragen(z, lambda t, ok=True: meld.append(t), "Scheiben wie beim Kleinwagen")
    z2 = entscheidung.zu_ziel(k, b, "palette", 1)
    assert entscheidung.verwerfen(z2, lambda *a: True, lambda t, ok=True: meld.append(t))
    warte(sek=0.2)
    assert e.rundenleiste.isVisibleTo(e)
    t = e.rundenleiste.text.text()
    assert t.startswith("📋 Bewertungsrunde 1: 1 Rückgabe, 1 verworfen · 1 Wunsch · endet in")
    assert e.rundenleiste.b_fertig.text() == "Runde fertig – an die KI"
    wuensche = [m for m in chat.alle(p) if m.get("art") == "wunsch"]
    assert wuensche and all(m.get("runde") == 1 for m in wuensche)
    _klick(e.rundenleiste.b_fertig)
    warte(sek=0.2)
    assert not e.rundenleiste.isVisibleTo(e)
    ende = [m for m in chat.alle(p) if m.get("runde_ende")]
    assert len(ende) == 1 and "↩ Lieferwagen v1 – an die KI zurück (1 Wunsch)" in ende[0]["text"]
    assert "🗑 Palette v1 – verworfen" in ende[0]["text"]
    # 3D-Ansicht: dieselbe Leiste; Abnehmen dort startet die nächste Runde
    k.waehle(b, "kleinwagen", 1)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.2)
    assert not s.rundenleiste.isVisibleTo(s)
    s._abnehmen()
    warte(sek=0.2)
    # AU4: neben „Wartet auf dich“ steht die Runde kurz („📋 Runde 2: …“), der lange Text im Tooltip
    assert s.rundenleiste.isVisibleTo(s) and "Runde 2: 1 Abnahme" in s.rundenleiste.text.text()
    assert "Bewertungsrunde 2: 1 Abnahme" in (s.rundenleiste.text.text() + s.rundenleiste.text.toolTip())
    assert runden.stand(p)["modelle"] == ["kleinwagen"]


def test_neu_kneten_zaehlt_als_rueckgabe(ws):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from app.kontext import Kontext
    from app.ui import entscheidung
    from core.dienste import projekte, runden

    class _WS:
        def einreihen(self, art, daten):
            return "j1"
    p, b, _ids = _projekt()
    (projekte.modell_pfad(p, b, "palette") / "quellen").mkdir(exist_ok=True)
    png(projekte.modell_pfad(p, b, "palette") / "quellen" / "referenz.png")
    kx = Kontext()
    kx.setze_projekt(p)
    kx.waehle(b, "palette", 1)
    kx.warteschlange = _WS()
    from app import kneten
    alt = kneten.einreihen
    kneten.einreihen = lambda *a, **kw: (True, "Eingereiht.")
    try:
        assert entscheidung.neu_kneten(kx, lambda *a: None, "Bretter dicker", ["form"])
    finally:
        kneten.einreihen = alt
    st = runden.stand(p)
    assert st["laeuft"] and st["zahlen"]["rueckgabe"] == 1
    u = runden.letzte_urteile(runden.runden(p)[1])
    assert [(x["modell"], x["urteil"]) for x in u] == [("palette", "neu_kneten")]


def test_plan_karte_im_chat(fenster, ws):
    from app.ui.chat import NachrichtBlase
    from core.dienste import chat, runden
    p, b, _ids = _projekt()
    runden.urteil(p, "zurueck", b, "kleinwagen", 1)
    m = runden.abschliessen(p)
    plan = chat.schreiben(p, "ki", "Plan zur Runde: …", name="KI", antwort_auf=[m["id"]])
    bl = NachrichtBlase(plan, p, False, False)
    assert bl.property("plan") is True
    from PySide6.QtWidgets import QLabel
    assert any(w.text() == "📋 Plan zur Runde 1" for w in bl.findChildren(QLabel))
    assert bl.b_plan_ok is not None and bl.b_plan_ok.text() == "✓ passt, los"
    bl.b_plan_ok.click()
    assert bl.b_plan_ok.text() == "✓ bestätigt" and not bl.b_plan_ok.isEnabled()
    assert runden.plan_bestaetigt(p, 1)
    bl2 = NachrichtBlase(plan, p, False, True)                       # neu gebaut (auch kompakt): schon bestätigt
    assert bl2.b_plan_ok is None
    ende = NachrichtBlase(m, p, False, False)
    assert ende.property("runde_ende") is True and ende.property("plan") is False
    bl.deleteLater(), bl2.deleteLater(), ende.deleteLater()


def test_neue_dateien_ohne_private_pfade():
    wurzel = Path(__file__).resolve().parent.parent
    for rel in ("core/dienste/runden.py", "app/ui/runden_leiste.py", "tests/test_ru1.py"):
        text = (wurzel / rel).read_text(encoding="utf-8")
        for wort in ("/ho" + "me/", "/me" + "dia/", "@gm" + "ail", "Claude" + "projekte"):
            assert wort not in text, (rel, wort)
