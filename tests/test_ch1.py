"""CH1: Planer-Nachrichten im Werkstatt-Chat (von="planer") und schnellerer Chat-Verlauf (zuerst nur die letzten
Nachrichten, „Ältere laden“, ein Stylesheet am Verlauf statt je Blase). Dazu die Zwischenspeicher für „Entscheiden“.

Nur neutrale Demodaten in einer leeren Temp-Werkstatt (conftest.werkstatt_tmp)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import mcp_server
from core.dienste import chat, projekte

PROG = Path(__file__).resolve().parent.parent


def _projekt(name="Demo"):
    return projekte.anlegen(name, "godot")["id"]


def _rpc(werkzeug, **args):
    return mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": werkzeug, "arguments": args}})["result"]


def _daten(r):
    return json.loads(r["content"][0]["text"])


# ---------------------------------------------------------------- Planer: Dienst
def test_planer_schreiben_offen_und_zustellung():
    p = _projekt()
    m = chat.planer_schreiben(p, "Bitte die Kiste neu exportieren", {"modell": "kiste"})
    assert m["von"] == "planer" and m["name"] == "Planer" and m["braucht_antwort"] and m["bezug"]["modell"] == "kiste"
    assert [x["id"] for x in chat.offen(p)["an_ki"]] == [m["id"]]
    assert chat.ungelesen(p) == 0 and chat.ist_gelesen(m, chat.lesestand(p))      # an die KI, nicht an Timo
    assert chat.zustellung(m, chat.ki_lesestand(p), chat.beantwortete_ids(p)) == "gesendet"
    chat.ki_abgeholt_setzen(p, [m])
    assert chat.zustellung(m, chat.ki_lesestand(p), chat.beantwortete_ids(p)) == "abgeholt"
    chat.schreiben(p, "ki", "Erledigt", antwort_auf=[m["id"]])
    assert chat.offen(p)["an_ki"] == []
    assert chat.zustellung(m, chat.ki_lesestand(p), chat.beantwortete_ids(p)) == "beantwortet"
    info = chat.planer_schreiben(None, "Nur zur Info", braucht_antwort=False)     # allgemeiner Chat, ohne Antwort
    assert chat.offen(None)["an_ki"] == [] and info["von"] == "planer"


def test_planer_weckt_warten():
    p = _projekt()
    st = chat.warten([p], timeout=0.1, schlaf=0.05)
    threading.Timer(0.2, lambda: chat.planer_schreiben(p, "Aufwachen")).start()
    t0 = time.monotonic()
    erg = chat.warten([p], timeout=8, seit=st["stand"], schlaf=0.05)
    assert not erg["timeout"] and erg["neu"][0]["von"] == "planer" and time.monotonic() - t0 < 5


def test_planer_cli(werkstatt_tmp):
    p = _projekt()
    env = dict(os.environ, KNETOMATI_WERKSTATT=str(werkstatt_tmp))
    r = subprocess.run([sys.executable, "-m", "core.dienste.chat", "planer", p, "Hallo von der Kommandozeile",
                        "--modell", "kiste"], cwd=PROG, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    aus = json.loads(r.stdout.strip().splitlines()[-1])
    m = chat.lesen(p)[-1]
    assert aus["id"] == m["id"] and m["von"] == "planer" and m["bezug"]["modell"] == "kiste"
    assert chat.main(["planer", "gibt_es_nicht", "x"]) == 1                     # unbekanntes Projekt: Fehler, kein Absturz
    assert chat.main(["planer", "-", "Allgemein", "--ohne-antwort"]) == 0
    assert chat.lesen(None)[-1]["von"] == "planer" and not chat.lesen(None)[-1].get("braucht_antwort")


# ---------------------------------------------------------------- Planer: MCP
def test_mcp_planer_lesen_offen_aber_nicht_schreiben():
    p = _projekt()
    m = chat.planer_schreiben(p, "Hinweis vom Planer")
    o = _daten(_rpc("chat_offen", projekt=p, bilder=False))
    assert o[p]["an_ki"][0]["id"] == m["id"] and o[p]["an_ki"][0]["von"] == "planer"
    assert chat.zustellung(m, chat.ki_lesestand(p), set()) == "abgeholt"          # chat_offen zählt als abgeholt
    lr = _daten(_rpc("chat_lesen", projekt=p, von="planer"))
    assert [x["von"] for x in lr["nachrichten"]] == ["planer"]
    schema = next(t for t in mcp_server.TOOLS if t[0] == "chat_lesen")[2]
    assert "planer" in schema["properties"]["von"]["enum"]
    # Externe KIs dürfen sich nicht als Planer ausgeben
    assert _rpc("chat_schreiben", projekt=p, text="Ich bin der Planer", von="planer").get("isError")
    schema = next(t for t in mcp_server.TOOLS if t[0] == "chat_schreiben")[2]
    assert "planer" not in schema["properties"]["von"]["enum"]
    assert all(x["von"] != "planer" or x["id"] == m["id"] for x in chat.lesen(p))


def test_mcp_warten_liefert_planer():
    p = _projekt()
    st = _daten(_rpc("chat_warten", projekt=p, timeout=0.1))
    threading.Timer(0.2, lambda: chat.planer_schreiben(p, "Neu vom Planer")).start()
    erg = _daten(_rpc("chat_warten", projekt=p, timeout=8, seit=st["stand"]))
    assert not erg["timeout"] and erg["neu"][0]["von"] == "planer"


# ---------------------------------------------------------------- Oberfläche
def _verlauf_zeigen(v, msgs, p, zustell=None):
    v.zeige(msgs, p, {"bis_nr": 0, "ids": []}, set(), "leer", lambda b: None, zustell or {})


def test_planer_blase_links_violett_mit_zustellung():
    from PySide6.QtWidgets import QLabel
    from app.ui import chat as ui
    p = _projekt()
    m = chat.planer_schreiben(p, "Hinweis")
    v = ui.ChatVerlauf(kompakt=False)
    _verlauf_zeigen(v, chat.lesen(p), p, ui.zustell_status(p, chat.lesen(p)))
    b = v.blasen[-1]
    assert b.property("von") == "planer" and b.zustell == "gesendet" and b.zustell_text is not None
    name = b.findChild(QLabel, "chat_name")
    assert name.text().startswith("🛠") and "Planer" in name.text() and name.property("von") == "planer"
    assert b.styleSheet() == "" and name.styleSheet() == ""                       # Stil kommt vom Verlauf
    qss = v.widget().styleSheet()
    assert 'QFrame#chat_nachricht[von="planer"]' in qss and ui.FARBE_VON["planer"] in qss
    reihe = v.lay.itemAt(v.KOPF).layout()
    assert reihe.itemAt(0).widget() is b                                         # links (wie die KI): Blase zuerst
    leg = ui.chat_legende()
    assert len([w for w in leg.findChildren(QLabel) if w.objectName().startswith("chat_legende_")]) == 3
    assert m["id"] in ui.zustell_status(p, chat.lesen(p))


def test_blasen_ohne_eigene_stylesheets():
    from PySide6.QtWidgets import QWidget
    from app.ui import chat as ui
    p = _projekt()
    chat.schreiben(p, "timo", "Frage", bezug={"modell": "kiste", "version": 1}, arten=["form"])
    chat.schreiben(p, "ki", "Antwort mit Rückfrage", frage=True)
    chat.schreiben(p, "system", "Statuswechsel")
    v = ui.ChatVerlauf(kompakt=True)
    msgs = chat.lesen(p)
    _verlauf_zeigen(v, msgs, p, ui.zustell_status(p, msgs))
    assert len(v.blasen) == 3
    for b in v.blasen:
        assert all(not w.styleSheet() for w in [b] + b.findChildren(QWidget)), b.m["text"]
    text = v.blasen[2].text
    assert text.property("system") is True and text.objectName() == "chat_text"


def test_verlauf_zuerst_nur_die_letzten_und_aeltere_laden():
    from app.ui import chat as ui
    p = _projekt()
    for i in range(ui.ZEIGEN_ANFANG + 25):
        chat.schreiben(p, "ki" if i % 2 else "timo", f"Nachricht {i}")
    msgs = chat.lesen(p)
    v = ui.ChatVerlauf()
    _verlauf_zeigen(v, msgs, p)
    assert len(v.blasen) == ui.ZEIGEN_ANFANG and v.aeltere_n == 25
    assert v.blasen[-1].m["text"] == f"Nachricht {ui.ZEIGEN_ANFANG + 24}"
    assert v.b_aelter.isVisibleTo(v) and "25" in v.b_aelter.text()
    alte = list(v.blasen)
    v.aeltere_laden()
    assert len(v.blasen) == ui.ZEIGEN_ANFANG + 25 and v.aeltere_n == 0 and not v.b_aelter.isVisibleTo(v)
    assert v.blasen[0].m["text"] == "Nachricht 0" and v.blasen[25:] == alte    # nur vorn eingefügt, Rest bleibt
    texte = [v.lay.itemAt(v.KOPF + i).layout() for i in range(len(v.blasen))]
    assert all(t is not None for t in texte)                                     # Reihenfolge im Layout stimmt
    gebaut = [next(r.itemAt(j).widget() for j in range(r.count()) if r.itemAt(j).widget()) for r in texte]
    assert gebaut == v.blasen
    # neue Nachricht: eine Blase dazu, nichts neu gebaut
    chat.schreiben(p, "ki", "Ganz neu")
    _verlauf_zeigen(v, chat.lesen(p), p)
    assert v.blasen[:-1] == v.blasen[:len(v.blasen) - 1] and v.blasen[-1].m["text"] == "Ganz neu"
    assert v.blasen[-2] is alte[-1]
    # anderer Chat: wieder nur die letzten
    q = _projekt("Zweites")
    for i in range(ui.ZEIGEN_ANFANG + 5):
        chat.schreiben(q, "ki", f"Q {i}")
    _verlauf_zeigen(v, chat.lesen(q), q)
    assert len(v.blasen) == ui.ZEIGEN_ANFANG and v.aeltere_n == 5


def test_gelesen_nimmt_nur_die_marke_weg():
    from app.ui import chat as ui
    p = _projekt()
    for i in range(5):
        chat.schreiben(p, "ki", f"K {i}")
    msgs = chat.lesen(p)
    v = ui.ChatVerlauf()
    v.zeige(msgs, p, chat.lesestand(p), set(), "leer", lambda b: None, {})
    alt = list(v.blasen)
    assert all(b.neu_marke is not None for b in alt)
    chat.gelesen_setzen(p, alle_bis=chat.letzte_nr(p))
    v.zeige(chat.lesen(p), p, chat.lesestand(p), set(), "leer", lambda b: None, {})
    assert v.blasen == alt and all(b.neu_marke.isHidden() for b in alt)           # gleiche Blasen, Marke weg


def test_hochscrollen_laedt_aeltere():
    from PySide6.QtWidgets import QApplication, QScrollBar
    from app.ui import chat as ui
    p = _projekt()
    for i in range(ui.ZEIGEN_ANFANG + 10):
        chat.schreiben(p, "ki", f"Nachricht {i} " + "lang " * 30)
    v = ui.ChatVerlauf()
    v.resize(600, 400)
    v.show()
    _verlauf_zeigen(v, chat.lesen(p), p)
    for _ in range(5):
        QApplication.processEvents()
    sb = v.verticalScrollBar()
    assert sb.maximum() > 0 and v.aeltere_n == 10
    sb.setValue(0)                                    # Sprung durch Programm: lädt nichts nach
    QApplication.processEvents()
    assert v.aeltere_n == 10
    sb.triggerAction(QScrollBar.SliderAction.SliderToMinimum)      # Bedienung bis zum Anschlag oben
    for _ in range(5):
        QApplication.processEvents()
    assert v.aeltere_n == 0 and len(v.blasen) == ui.ZEIGEN_ANFANG + 10
    assert sb.value() > 0                                          # Blick bleibt bei den bisher obersten Nachrichten
    v.hide()


# ---------------------------------------------------------------- Zwischenspeicher „Entscheiden“
def test_schaden_pruefung_gemerkt_und_neu_bei_aenderung(tmp_path, monkeypatch):
    from core.dienste import schaden
    vd = tmp_path / "v1"
    vd.mkdir()
    (vd / "modell.glb").write_bytes(b"x" * 10)
    aufrufe = []
    monkeypatch.setattr(schaden, "pruefen", lambda *_a, **_k: aufrufe.append(1) or
                        {"ok": True, "punkte": [{"punkt": "a", "ok": True, "text": str(len(aufrufe))}]})
    schaden._PRUEF_SPEICHER.clear()
    a = schaden.version_pruefen(vd, {"lod0": 100})
    a["punkte"].append("kaputt")                                   # Kopie: Speicher bleibt heil
    b = schaden.version_pruefen(vd, {"lod0": 100})
    assert len(aufrufe) == 1 and b["punkte"] == [{"punkt": "a", "ok": True, "text": "1"}]
    schaden.version_pruefen(vd, {"lod0": 200})                     # anderes Budget
    assert len(aufrufe) == 2
    (vd / "modell.glb").write_bytes(b"y" * 12)                     # GLB geändert
    schaden.version_pruefen(vd, {"lod0": 100})
    assert len(aufrufe) == 3
    (vd / "beilagen").mkdir()
    (vd / "beilagen" / "zustaende.json").write_text("{}", encoding="utf-8")
    schaden.version_pruefen(vd, {"lod0": 100})
    assert len(aufrufe) == 4
    schaden._PRUEF_SPEICHER.clear()


def test_versionen_uebersicht_gemerkt_und_aktuell(fenster, ws, monkeypatch):
    from app import kern
    from app.ui import entscheidung
    from core.dienste import versionen
    from tests.test_gui import _auswahl
    pid, b, m, n, vd = _auswahl(fenster, ws)
    k = fenster.kontext
    erst = entscheidung.versionen_uebersicht(k)
    zaehler = []
    echt = versionen.manifest_lesen
    monkeypatch.setattr(versionen, "manifest_lesen", lambda p: zaehler.append(1) or echt(p))
    zweit = entscheidung.versionen_uebersicht(k)
    assert zweit == erst and zaehler == []                         # aus dem Speicher
    zweit[0]["vorschauen"].append("kaputt")
    assert entscheidung.versionen_uebersicht(k) == erst            # Kopie
    eintrag = next(v for v in erst if v["modell"] == m)
    neu_status = "abgenommen" if eintrag["status"] != "abgenommen" else "abnahme"
    versionen.manifest_aendern(vd, status=neu_status)              # Manifest geändert: neu gelesen
    dritt = entscheidung.versionen_uebersicht(k)
    assert zaehler and next(v for v in dritt if v["modell"] == m)["status"] == neu_status
    assert echt(vd).get("status") == neu_status and kern.wert("versionen.manifest_lesen", vd, standard={})


# ---------------------------------------------------------------- Öffentliches Repo
def test_keine_pfade_oder_adressen():
    for datei in ("tests/test_ch1.py", "core/dienste/chat.py", "app/ui/chat.py"):
        text = (PROG / datei).read_text(encoding="utf-8")
        for verboten in ("/" + "home/", "/" + "media/"):
            assert verboten not in text, datei
        assert not re.search(r"[\w.]+@[\w-]+\.(de|com|org|net)\b", text), datei


from tests.test_gui import fenster, ws  # noqa: E402,F401


# ================================================================ CH1 (27.12.): schwebender Chat, Gespräche, Planer als Partner
def _planer_skript(tmp_path, stdin=False):
    """Kleines Ersatzprogramm für den Weckbefehl: schreibt Argumente (und stdin) in eine Datei."""
    aus = tmp_path / "geweckt.json"
    skript = tmp_path / "wecken.py"
    skript.write_text(
        "import json, sys\n"
        f"daten = sys.stdin.read() if {stdin!r} else ''\n"
        f"json.dump({{'argv': sys.argv[1:], 'stdin': daten}}, open({str(aus)!r}, 'w'))\n", encoding="utf-8")
    return skript, aus


def _einstellen(befehl, **mehr):
    from core import pfade
    (pfade.daten()).mkdir(parents=True, exist_ok=True)
    (pfade.daten() / chat.PLANER_EINSTELLUNG).write_text(json.dumps(dict(befehl=befehl, **mehr)), encoding="utf-8")


def _bis(fn, sek=10.0):
    ende = time.monotonic() + sek
    while time.monotonic() < ende:
        if fn():
            return True
        time.sleep(0.05)
    return False


def test_planer_gespraech_nicht_fuer_modellbau_und_antwort_an_timo():
    p = _projekt()
    g = chat.neue_gespraech_id()
    f = chat.schreiben(p, "timo", "Wie exportiere ich alles?", name="Timo", an="planer", gespraech=g, gespraech_art="frage")
    assert f["an"] == "planer" and f["braucht_antwort"] and chat.kanal(f) == "planer"
    assert chat.offen(p)["an_ki"] == []                                     # nie an die Modellbau-KI
    assert [m["id"] for m in chat.offen_planer(p)] == [f["id"]]
    assert chat.zustellung(f, chat.ki_lesestand(p), chat.beantwortete_ids(p)) == "gesendet"
    a = chat.planer_schreiben(p, "Über Projekt → Exportieren.", antwort_auf=[f["id"]])
    assert a["gespraech"] == g and a["an"] == "planer" and a["gespraech_art"] == "frage" and not a.get("braucht_antwort")
    assert chat.offen_planer(p) == [] and chat.offen(p)["an_ki"] == []
    assert chat.zustellung(f, chat.ki_lesestand(p), chat.beantwortete_ids(p)) == "beantwortet"
    assert chat.ungelesen(p) == 1 and not chat.ist_gelesen(a, chat.lesestand(p))      # Antwort ist für Timo neu
    hinweis = chat.planer_schreiben(p, "Hinweis an die KI")                  # ohne Gespräch: wie bisher an die KI
    assert chat.kanal(hinweis) == "modellbau" and [m["id"] for m in chat.offen(p)["an_ki"]] == [hinweis["id"]]
    gs = chat.gespraeche(p)
    assert gs[0]["id"] == g and gs[0]["an"] == "planer" and gs[0]["n"] == 2 and gs[0]["titel"].startswith("Wie exportiere")
    assert chat.lesen(p, filt={"gespraech": g}) and len(chat.lesen(p, filt={"an": "planer"})) == 2
    with pytest.raises(ValueError):
        chat.schreiben(p, "timo", "x", an="jemand")
    with pytest.raises(ValueError):
        chat.schreiben(p, "timo", "x", gespraech_art="bauen")


def test_ki_antwort_landet_im_gespraech_und_anhaenge():
    p = _projekt()
    g = chat.neue_gespraech_id()
    f = chat.schreiben(p, "timo", "Warum so dick?", gespraech=g, gespraech_art="frage",
                       anhaenge=[{"art": "version", "modell": "kiste", "version": "v2", "geheim": "weg"},
                                 {"art": "unbekannt", "titel": "weg"}, {"art": "seite", "seite": "werkstatt"}])
    assert f["anhaenge"] == [{"art": "version", "modell": "kiste", "version": 2}, {"art": "seite", "seite": "werkstatt"}]
    k = chat.schreiben(p, "ki", "Weil das Bild es so zeigt.", antwort_auf=[f["id"]])
    assert k["gespraech"] == g and k["gespraech_art"] == "frage" and "an" not in k
    assert chat.offen(p)["an_ki"] == []


def test_warten_und_mcp_ohne_planer_gespraech():
    p = _projekt()
    st = chat.warten([p], timeout=0.05, schlaf=0.02)
    chat.schreiben(p, "timo", "An den Planer", an="planer")
    erg = chat.warten([p], timeout=0.3, seit=st["stand"], schlaf=0.02)
    assert erg["timeout"] and erg["neu"] == []                               # weckt die Modellbau-KI nicht
    g = chat.neue_gespraech_id()
    f = chat.schreiben(p, "timo", "Nur eine Frage", gespraech=g, gespraech_art="frage")
    erg = _daten(_rpc("chat_warten", projekt=p, timeout=5, seit=st["stand"]))
    assert [m["id"] for m in erg["neu"]] == [f["id"]] and "frage_hinweis" in erg
    o = _daten(_rpc("chat_offen", projekt=p, bilder=False))
    assert [m["id"] for m in o[p]["an_ki"]] == [f["id"]] and o["frage_hinweis"] == chat.FRAGE_HINWEIS
    lr = _daten(_rpc("chat_lesen", projekt=p))                                # lesen zeigt alles …
    assert any(m.get("an") == "planer" for m in lr["nachrichten"])
    planer = next(m for m in chat.lesen(p) if m.get("an") == "planer")      # … „abgeholt“ gilt nur für die eigenen
    assert chat.zustellung(planer, chat.ki_lesestand(p), set()) == "gesendet"


def test_planer_benachrichtigung_befehl_ohne_shell(tmp_path):
    p = _projekt()
    assert not chat.planer_wird_benachrichtigt()
    chat.schreiben(p, "timo", "ohne Einstellung", an="planer")
    from core import pfade
    assert not (pfade.daten() / chat.PLANER_POST).exists()                  # ohne Einstellung passiert nichts
    skript, aus = _planer_skript(tmp_path)
    falle = tmp_path / "falle"
    _einstellen([sys.executable, str(skript), "{datei}", "{id}", "{projekt}", "{gespraech}"])
    assert chat.planer_wird_benachrichtigt()
    text = f'Hallo $(touch {falle}) `touch {falle}`; "Anführung" {{datei}}'
    g = chat.neue_gespraech_id()
    m = chat.schreiben(p, "timo", text, an="planer", gespraech=g)
    assert _bis(lambda: aus.exists())
    argv = json.loads(aus.read_text())["argv"]
    assert argv[1:] == [m["id"], p, g] and not falle.exists()
    post = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    assert post["text"] == text and post["id"] == m["id"] and post["antworten_mit"][-1] == m["id"]
    assert _bis(lambda: chat.zustellung(m, chat.ki_lesestand(p), set()) == "abgeholt")   # „an Planer gemeldet“
    assert chat.ki_lesestand(p)["bis_nr"] == 0                               # Lesezeiger der KI bleibt
    # stdin statt Argument; Nachrichten an die KI wecken den Planer nicht
    aus.unlink()
    skript, aus = _planer_skript(tmp_path, stdin=True)
    _einstellen([sys.executable, str(skript)], eingabe="stdin")
    chat.schreiben(p, "timo", "An die KI")
    time.sleep(0.3)
    assert not aus.exists()
    chat.schreiben(p, "timo", "Über stdin", an="planer")
    assert _bis(lambda: aus.exists() and json.loads(aus.read_text())["stdin"])
    assert json.loads(json.loads(aus.read_text())["stdin"])["text"] == "Über stdin"
    _einstellen("kein Shell-String")                                          # ungültig: wie nicht eingerichtet
    assert not chat.planer_wird_benachrichtigt()


def test_planer_cli_antwort_findet_chat_und_gespraech(werkstatt_tmp):
    p = _projekt()
    g = chat.neue_gespraech_id()
    f = chat.schreiben(p, "timo", "Frage an den Planer", an="planer", gespraech=g)
    env = dict(os.environ, KNETOMATI_WERKSTATT=str(werkstatt_tmp))
    r = subprocess.run([sys.executable, "-m", "core.dienste.chat", "planer-offen"], cwd=PROG, env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and [m["id"] for m in json.loads(r.stdout)] == [f["id"]]
    assert chat.main(["planer", "-", "Antwort vom Planer", "--antwort-auf", f["id"]]) == 0   # „-“: Chat wird gefunden
    a = chat.lesen(p)[-1]
    assert a["von"] == "planer" and a["gespraech"] == g and a["an"] == "planer" and a["antwort_auf"] == [f["id"]]
    assert chat.offen_planer(p) == [] and chat.lesen(None) == []
    assert chat.main(["planer", p, "Noch was", "--gespraech", g]) == 0
    assert chat.lesen(p)[-1]["an"] == "planer" and chat.lesen(p)[-1]["gespraech"] == g


def test_kontext_chips_aus_mime_und_bezug(tmp_path):
    from PySide6.QtCore import QMimeData, QUrl
    from app.ui import chat_kontext as ck
    from app.ui.chat import bezug_aus_chips
    from tests.test_gui import png
    bild = tmp_path / "muster.png"
    png(bild)
    datei = tmp_path / "notiz.txt"
    datei.write_text("x")
    md = ck.mime_fuer([{"art": "rezept", "rezept": "r1", "titel": "Kiste"}])
    md.setData(ck.MIME_AUFTRAG, b"a-1\nfreigegeben")
    md.setUrls([QUrl.fromLocalFile(str(bild)), QUrl.fromLocalFile(str(datei))])
    assert ck.kann(md) and not ck.kann(QMimeData())
    chips = ck.chips_aus_mime(md, None)
    assert [c["art"] for c in chips] == ["rezept", "auftrag", "bild", "datei"] and chips[1]["auftrag"] == "a-1"
    assert ck.chip_text({"art": "version", "modell": "kiste", "version": 2}) == "🧊 kiste v2"
    b = bezug_aus_chips([{"art": "version", "projekt": "anderes", "modell": "x"},
                         {"art": "version", "projekt": "p", "bereich": "b", "modell": "kiste", "version": 2},
                         {"art": "auftrag", "auftrag": "a-1"}], "p")
    assert b == {"bereich": "b", "modell": "kiste", "version": 2, "auftrag": "a-1"}


def test_umsetzbar_nur_juengste_antwort_bis_umsetzen():
    from app.ui.chat import umsetzbar_markieren
    ms = [{"id": "1", "von": "timo", "gespraech": "g", "gespraech_art": "frage"},
          {"id": "2", "von": "ki", "gespraech": "g", "gespraech_art": "frage"},
          {"id": "3", "von": "ki", "gespraech": "g", "gespraech_art": "frage"},
          {"id": "4", "von": "planer", "an": "planer", "gespraech": "h", "gespraech_art": "frage"},
          {"id": "5", "von": "ki", "gespraech_art": "frage"}]
    assert [m["id"] for m in umsetzbar_markieren(ms) if m.get("_umsetzbar")] == ["3", "4"]
    ms = [dict(m, _umsetzbar=False) for m in ms] + [{"id": "6", "von": "timo", "gespraech": "g", "gespraech_art": "umsetzen"}]
    assert [m["id"] for m in umsetzbar_markieren(ms) if m.get("_umsetzbar")] == ["4"]


# ---------------------------------------------------------------- schwebender Chat (Oberfläche)
def _rechteck(w, bezug):
    from PySide6.QtCore import QPoint, QRect
    return QRect(w.mapTo(bezug, QPoint(0, 0)), w.size())


def test_schwebechat_minimiert_offen_ort_und_leiste(fenster, ws):
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QAbstractButton
    from app import merker
    from app.ui import chat_schwebend as cs
    from tests.test_gui import modell_mit_version, warte
    pid, b, m, n, vd = modell_mit_version(ws)
    f = fenster
    f.kontext.setze_projekt(pid)
    f.kontext.waehle(b, m, n)
    f.zeige("werkstatt")
    sc = f.schwebechat
    w = f.centralWidget()
    assert warte(lambda: sc.knopf.isVisible(), 3) and not sc.ist_offen()
    feste = [_rechteck(x, w) for x in (f.navleiste, f._kopf, f.fuss)]
    seite = _rechteck(f.stapel, w)
    warte(sek=0.3)
    k = _rechteck(sc.knopf, w)
    assert seite.contains(k) and not any(k.intersects(r) for r in feste)
    for x in f.stapel.currentWidget().findChildren(QAbstractButton):            # kein Knopf der Seite darunter
        if x.isVisible():
            assert not k.intersects(_rechteck(x, w)), x.text()
    assert f.chat_leiste.isVisible()
    sc.knopf.click()
    assert warte(lambda: sc.isVisible(), 2) and not f.chat_leiste.isVisible()   # die Leiste tritt zurück
    warte(sek=0.3)
    seite = _rechteck(f.stapel, w)                                             # ohne Leiste breiter
    r = _rechteck(sc, w)
    assert seite.contains(r) and r.top() >= seite.top() + cs.FREI_OBEN - 1
    assert not any(r.intersects(x) for x in feste)
    assert merker.wert(cs.MERKER)["offen"] is True
    # verschieben und Größe ändern: bleibt im Bereich, wird gemerkt
    sc.verschieben(QPoint(-500, -500))
    assert sc.geometry().topLeft() == sc.bereich().topLeft()
    sc.groesse_aendern(5000, 5000, QRect(sc.geometry()))
    assert sc.bereich().contains(sc.geometry())
    sc.platzieren()
    sc.groesse_aendern(cs.MIN_B + 40, cs.MIN_H + 20, QRect(sc.geometry()))
    sc.verschieben(QPoint(sc.bereich().left() + 30, sc.bereich().top() + 20))
    sc.merken()
    alt = QRect(sc.geometry())
    sc.platzieren()
    assert sc.geometry() == alt and merker.wert(cs.MERKER)["breite"] == cs.MIN_B + 40
    # Esc minimiert
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    sc.panel.eingabe.feld.setFocus()
    QTest.keyClick(sc.panel.eingabe.feld, Qt.Key_Escape)
    assert warte(lambda: not sc.isVisible(), 2) and sc.knopf.isVisible() and f.chat_leiste.isVisible()
    assert merker.wert(cs.MERKER)["offen"] is False
    # 1184 × 800: Fenster bleibt im Seitenbereich
    f.resize(1184, 800)
    sc.oeffnen(True)
    warte(sek=0.3)
    seite = _rechteck(f.stapel, w)
    assert seite.contains(_rechteck(sc, w))
    # Seite „Chat“: dort ist die Seite selbst der Chat – Fenster und Knopf treten zurück, der Zustand bleibt
    f.zeige("chat")
    assert warte(lambda: not sc.isVisible() and not sc.knopf.isVisible(), 2) and sc.ist_offen()
    f.zeige("auftraege")
    assert warte(lambda: sc.isVisible(), 2)
    sc.oeffnen(False)


def test_schwebechat_frage_antwort_umsetzen_und_planer(fenster, ws):
    from tests.test_gui import modell_mit_version, warte
    pid, b, m, n, vd = modell_mit_version(ws)
    f = fenster
    f.kontext.setze_projekt(pid)
    f.kontext.waehle(b, m, n)
    f.zeige("werkstatt")
    sc = f.schwebechat
    sc.oeffnen(True)
    warte(sek=0.2)
    sc.aktuelles_anhaengen()                                                   # Werkstatt: das gezeigte Modell
    assert sc._chips and sc._chips[0]["modell"] == m and sc._chips[0]["version"] == n
    sc.panel.eingabe.feld.setPlainText("Geht das schlanker?")
    sc.panel.eingabe.b_senden.click()
    assert warte(lambda: chat.lesen(pid, filt={"gespraech": sc.panel.gespraech}), 3)
    t = chat.lesen(pid, filt={"gespraech": sc.panel.gespraech})[-1]
    assert t["gespraech_art"] == "frage" and "an" not in t and t["bezug"]["modell"] == m
    assert t["anhaenge"][0]["modell"] == m and sc._chips == []
    assert [x["id"] for x in chat.offen(pid)["an_ki"]] == [t["id"]]
    k = chat.schreiben(pid, "ki", "Ja, Klinge auf 8 mm.", name="KI", antwort_auf=[t["id"]])
    f._chat_sig = None
    f.chat_pruefen()
    assert warte(lambda: any(bl.b_umsetzen is not None for bl in sc.panel.verlauf.blasen), 3)
    blase = next(bl for bl in sc.panel.verlauf.blasen if bl.b_umsetzen is not None)
    assert blase.m["id"] == k["id"]
    blase.b_umsetzen.click()
    u = chat.lesen(pid)[-1]
    assert u["von"] == "timo" and u["art"] == "wunsch" and u["gespraech_art"] == "umsetzen" and u["antwort_auf"] == [k["id"]]
    assert u["gespraech"] == t["gespraech"] and sc.panel.gespraech_art == "umsetzen" and sc.art.index() == 1
    assert warte(lambda: all(bl.b_umsetzen is None for bl in sc.panel.verlauf.blasen), 3)
    # Partner wechseln: Gespräch hat Nachrichten → neues Gespräch mit dem Planer
    erstes = sc.panel.gespraech
    sc.partner.knoepfe[1].click()
    assert sc.panel.gespraech != erstes and sc.panel.an == "planer"
    assert "nicht automatisch benachrichtigt" in sc.hinweis.text()
    sc.panel.eingabe.feld.setPlainText("Warum ruckelt die 3D-Ansicht?")
    sc.panel.eingabe.b_senden.click()
    assert warte(lambda: chat.offen_planer(pid), 3)
    assert chat.offen_planer(pid)[0]["gespraech"] == sc.panel.gespraech
    assert [x["id"] for x in chat.offen(pid)["an_ki"]] == [u["id"]]           # Planer-Frage nicht für die KI
    # Gesprächsauswahl: beide Fäden, Wechsel zurück stellt Partner und Art wieder her
    ids = [sc.gespraeche.itemData(i) for i in range(sc.gespraeche.count())]
    assert erstes in ids and sc.panel.gespraech in ids
    sc.gespraeche.setCurrentIndex(ids.index(erstes))
    sc._gespraech_gewaehlt()
    assert sc.panel.gespraech == erstes and sc.panel.an is None and sc.partner.index() == 0
    # Neues Gespräch: leer, Art wieder „Frage“
    sc.b_neu.click()
    assert sc.panel.gespraech not in ids and sc.panel.gespraech_art == "frage" and sc.art.index() == 0
    assert sc.gespraeche.currentText().startswith("✨")


def test_schwebechat_ablegen_und_projektbaum_ziehbar(fenster, ws, tmp_path):
    from PySide6.QtCore import QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent
    from app.ui import chat_kontext as ck
    from tests.test_gui import modell_mit_version, png, warte
    pid, b, m, n, vd = modell_mit_version(ws)
    f = fenster
    f.kontext.setze_projekt(pid)
    sc = f.schwebechat
    sc.oeffnen(True)
    warte(sek=0.2)
    bild = tmp_path / "vorlage.png"
    png(bild)
    md = ck.mime_fuer([{"art": "modell", "projekt": pid, "bereich": b, "modell": m}])
    md.setUrls([QUrl.fromLocalFile(str(bild))])
    ev = QDropEvent(QPointF(20, 20), Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)
    sc.dropEvent(ev)
    assert [c["art"] for c in sc._chips] == ["modell", "bild"]
    assert any(ch.objectName() == "schwebechat_chip" for ch in sc.chipzeile.findChildren(type(sc.b_aktuell)))
    sc.panel.eingabe.b_senden.click()                                          # nur Anhänge, ohne Text
    assert warte(lambda: chat.lesen(pid, filt={"gespraech": sc.panel.gespraech}), 3)
    t = chat.lesen(pid, filt={"gespraech": sc.panel.gespraech})[-1]
    assert t["bilder"] and t["text"].startswith("📎") and t["bezug"]["modell"] == m
    # Projektbaum: Modell-Einträge liefern Chips, Projekte/Bereiche nicht
    baum = f.baum
    from app.ui.projektbaum import ROLLE
    from PySide6.QtWidgets import QTreeWidgetItemIterator
    it = QTreeWidgetItemIterator(baum.baum)
    arten = {}
    while it.value():
        d = it.value().data(0, ROLLE)
        arten[d[0]] = baum._chat_chips(it.value())
        it += 1
    assert arten["projekt"] == [] and arten["bereich"] == []
    assert arten["modell"][0]["modell"] == m and arten["modell"][0]["projekt"] == pid


def test_neue_dateien_ohne_pfade_oder_adressen():
    for datei in ("app/ui/chat_schwebend.py", "app/ui/chat_kontext.py", "doku/PLANER_BENACHRICHTIGUNG.md"):
        text = (PROG / datei).read_text(encoding="utf-8")
        for verboten in ("/" + "home/", "/" + "media/"):
            assert verboten not in text, datei
        assert not re.search(r"[\w.]+@[\w-]+\.(de|com|org|net)\b", text), datei
