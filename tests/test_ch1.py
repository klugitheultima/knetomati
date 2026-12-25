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
