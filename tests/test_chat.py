"""Werkstatt-Chat (core/dienste/chat.py), KI-Verbindung (core/dienste/ki_verbindung.py) und die Chat-Werkzeuge im MCP-Server.

Nur neutrale Demodaten in einer leeren Temp-Werkstatt (conftest.werkstatt_tmp)."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import mcp_server
from core.dienste import auftraege, chat, ki_verbindung, projekte, versionen

PROG = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _quelle_zuruecksetzen():
    alt = dict(chat.QUELLE)
    mcp_server._KI.clear()
    yield
    chat.QUELLE.clear()
    chat.QUELLE.update(alt)
    mcp_server._KI.clear()


def _projekt(name="Demo"):
    return projekte.anlegen(name, "godot")["id"]


def _bild(pfad: Path, groesse=(1600, 900), farbe=(200, 120, 60)) -> Path:
    from PIL import Image
    Image.new("RGB", groesse, farbe).save(pfad)
    return pfad


def _modell_mit_version(p: str, bereich="b", modell="rohr", bild=True):
    projekte.bereich_anlegen(p, bereich)
    projekte.modell_anlegen(p, bereich, modell)
    n, vd = projekte.neue_version(p, bereich, modell)
    if bild:
        (vd / "vorschau").mkdir(exist_ok=True)
        _bild(vd / "vorschau" / "ansicht_0.png", (300, 200))
    return n, vd


# ---------------------------------------------------------------------------------------------- Datenmodell
def test_schreiben_lesen_bezug_und_bilder(tmp_path):
    p = _projekt()
    m1 = chat.schreiben(p, "timo", "Griff dicker", name="Timo", bezug={"bereich": "b", "modell": "rohr", "version": "v2"},
                        bilder=[_bild(tmp_path / "gross.png"), tmp_path / "fehlt.png"], arten=["form", "quatsch"])
    m2 = chat.schreiben(p, "ki", "Mach ich", name="Claude Code (Modellbau)", antwort_auf=m1["id"])
    assert (m1["nr"], m2["nr"]) == (1, 2)
    assert m1["bezug"] == {"bereich": "b", "modell": "rohr", "version": 2, "projekt": p}
    assert m1["arten"] == ["form"] and m1["braucht_antwort"] is True and "braucht_antwort" not in m2
    assert len(m1["bilder"]) == 1 and m1["bilder"][0].startswith("chat_bilder/")
    from PIL import Image
    with Image.open(chat.bild_pfad(p, m1["bilder"][0])) as im:
        assert max(im.size) == chat.BILD_KANTE                      # verkleinert abgelegt
    alle = chat.lesen(p)
    assert [m["text"] for m in alle] == ["Griff dicker", "Mach ich"]
    assert chat.lesen(p, seit=1)[0]["id"] == m2["id"]
    assert [m["id"] for m in chat.lesen(p, filt={"modell": "rohr"})] == [m1["id"]]
    assert chat.schild(m1) == "rohr v2" and chat.schild(m2) == ""
    with pytest.raises(ValueError):
        chat.schreiben(p, "jemand", "x")
    with pytest.raises(ValueError):
        chat.schreiben(p, "timo", "   ")
    # allgemeiner Chat ohne Projekt
    chat.schreiben(None, "timo", "Hallo allgemein")
    assert (chat.pfad(None)).is_file() and chat.lesen(None)[0]["text"] == "Hallo allgemein"
    assert chat.alle("gibt_es_nicht") == []


def test_schluessel_verhindert_duplikate():
    p = _projekt()
    assert chat.schreiben(p, "system", "eins", schluessel="x:1") is not None
    assert chat.schreiben(p, "system", "nochmal", schluessel="x:1") is None
    assert len(chat.lesen(p)) == 1


def test_halbe_zeile_wird_uebersprungen_und_repariert():
    p = _projekt()
    chat.schreiben(p, "timo", "vorher")
    with open(chat.pfad(p), "ab") as f:                              # Absturz mitten im Schreiben
        f.write(b'{"id": "kaputt", "text": "hal')
    assert [m["text"] for m in chat.lesen(p)] == ["vorher"]
    chat.schreiben(p, "timo", "nachher")
    zeilen = chat.pfad(p).read_bytes().split(b"\n")
    assert [m["text"] for m in chat.lesen(p)] == ["vorher", "nachher"]
    assert any(z.startswith(b'{"id": "kaputt"') for z in zeilen)     # nichts gelöscht, nur übersprungen


_SCHREIBER = """
import sys
sys.path.insert(0, {prog!r})
from core.dienste import chat
for i in range({n}):
    chat.schreiben({p!r}, {von!r}, f"{{sys.argv[1]}} {{i}}")
"""


def test_sperre_zwei_prozesse_gleichzeitig(werkstatt_tmp):
    """App und MCP-Server schreiben gleichzeitig: keine verlorenen oder doppelten Nummern, jede Zeile ganz."""
    p = _projekt()
    env = dict(os.environ, KNETOMATI_WERKSTATT=str(werkstatt_tmp))
    procs = [subprocess.Popen([sys.executable, "-c", _SCHREIBER.format(prog=str(PROG), n=60, p=p, von=von), name], env=env)
             for von, name in (("timo", "app"), ("ki", "mcp"), ("system", "drei"))]
    for pr in procs:
        assert pr.wait(timeout=120) == 0
    roh = chat.pfad(p).read_text(encoding="utf-8").splitlines()
    assert len(roh) == 180 and all(json.loads(z)["id"] for z in roh)
    nrn = sorted(json.loads(z)["nr"] for z in roh)
    assert nrn == list(range(1, 181))


def test_lesestand_und_ungelesen():
    p = _projekt()
    chat.schreiben(p, "timo", "von mir")                             # eigene Nachrichten sind immer gelesen
    a = chat.schreiben(p, "ki", "eins", bezug={"modell": "rohr"})
    b = chat.schreiben(p, "system", "zwei", bezug={"modell": "kiste"})
    assert chat.ungelesen(p) == 2 and chat.ungelesen(p, {"modell": "rohr"}) == 1
    chat.gelesen_setzen(p, [b["id"]])
    assert chat.ungelesen(p) == 1 and chat.lesestand(p)["ids"] == [b["id"]]
    chat.gelesen_setzen(p, [a["id"]])
    assert chat.ungelesen(p) == 0
    assert chat.lesestand(p) == {"bis_nr": 3, "ids": []}             # zusammengefasst
    chat.schreiben(p, "ki", "drei")
    assert chat.ungelesen(p) == 1
    chat.gelesen_setzen(p, alle_bis=chat.letzte_nr(p))
    assert chat.ungelesen(p) == 0


def test_offen_antworten_fragen_und_markierungen():
    p = _projekt()
    n, vd = _modell_mit_version(p)
    mk = versionen.markierung_hinzu(vd, "Kante runder", [0, 1, 0])
    w1 = chat.schreiben(p, "timo", "Griff dicker", bezug={"bereich": "b", "modell": "rohr", "version": n})
    w2 = chat.schreiben(p, "timo", "Kante runder", bezug={"bereich": "b", "modell": "rohr", "version": n, "markierung": mk["nr"]})
    info = chat.schreiben(p, "timo", "nur zur Info", braucht_antwort=False)
    assert [m["id"] for m in chat.offen(p)["an_ki"]] == [w1["id"], w2["id"]]
    chat.schreiben(p, "ki", "Griff ist dicker", antwort_auf=[w1["id"]])
    versionen.markierung_erledigt(vd, mk["nr"], True)                # abgehakt per MCP → gilt als beantwortet
    assert chat.offen(p)["an_ki"] == [] and info["id"]
    q = chat.schreiben(p, "ki", "Wie hoch genau?", frage=True)
    assert [m["id"] for m in chat.offen(p)["fragen_an_timo"]] == [q["id"]]
    chat.schreiben(p, "timo", "2 m", antwort_auf=[q["id"]])
    o = chat.offen(p)
    assert o["fragen_an_timo"] == [] and len(o["an_ki"]) == 1        # Timos Antwort ist selbst wieder an die KI


# ---------------------------------------------------------------------------------------------- Automatische Einträge
def test_statuswechsel_landen_im_chat():
    p = _projekt()
    n, _vd = _modell_mit_version(p)
    a = auftraege.anlegen(p, {"titel": "Rohrstapel", "bereich": "b", "modell": "rohr", "beschreibung": "Drei Rohre"})
    auftraege.status_setzen(p, a["id"], "freigegeben", "in der Werkstatt freigegeben")
    auftraege.bearbeitung_setzen(p, a["id"], "Modellbau-KI", bis=30)
    auftraege.status_setzen(p, a["id"], "abnahme", "fertig")
    auftraege.bearbeitung_beenden(p, a["id"])
    auftraege.status_setzen(p, a["id"], "bereitgestellt", "Lieferung 2026-12-24_rohr")
    ms = chat.lesen(p)
    texte = [m["text"] for m in ms]
    assert texte[0].startswith("📥 Neuer Auftrag: Rohrstapel") and "Drei Rohre" in texte[0] and ms[0]["von"] == "timo"
    assert texte[1] == "▶ Freigegeben – Rohrstapel"                     # Floskel der App: ohne Notiz
    assert texte[2].startswith("🛠 KI arbeitet daran: Modellbau-KI")
    ab = ms[3]
    assert ab["text"] == f"🔍 v{n} liegt zur Abnahme – Rohrstapel" and ab["bezug"]["version"] == n and ab["bilder"]
    assert texte[4].startswith("✓ Bearbeitung beendet")
    assert texte[5] == "📦 Bereitgestellt – Rohrstapel\nLieferung 2026-12-24_rohr"
    assert all(m["von"] in ("system", "timo") for m in ms)
    assert ms[1]["schluessel"] == f"verlauf:{a['id']}:0"


def test_notiz_der_ki_wird_ki_nachricht_und_zurueck_von_timo():
    p = _projekt()
    a = auftraege.anlegen(p, {"titel": "Kiste", "bereich": "b", "modell": "kiste", "absender": "Modellbau-KI"})
    assert chat.lesen(p)[0]["von"] == "ki"                            # Auftrag von einer KI angelegt
    chat.QUELLE.update({"von": "ki", "name": "Modellbau-KI"})          # so setzt es der MCP-Server
    auftraege.status_setzen(p, a["id"], "abnahme", "Deckel jetzt mit Scharnier, bitte prüfen")
    chat.QUELLE.update({"von": "system", "name": ""})
    auftraege.status_setzen(p, a["id"], "zurueck", "Scharnier sitzt falsch herum", arten=["teile"])
    ms = chat.lesen(p)
    assert ms[1]["von"] == "ki" and ms[1]["name"] == "Modellbau-KI" and ms[1]["text"].startswith("Deckel jetzt mit Scharnier")
    assert ms[2]["von"] == "timo" and ms[2]["text"] == "Scharnier sitzt falsch herum" and ms[2]["arten"] == ["teile"]
    assert ms[2]["braucht_antwort"] is True


def test_zurueck_nach_wuenschen_fasst_nur_zusammen():
    p = _projekt()
    a = auftraege.anlegen(p, {"titel": "Kiste", "bereich": "b", "modell": "kiste"})
    chat.schreiben(p, "timo", "Deckel flacher", art="wunsch", bezug={"bereich": "b", "modell": "kiste"})
    auftraege.status_setzen(p, a["id"], "zurueck", "1) Deckel flacher")
    letzte = chat.lesen(p)[-1]
    assert letzte["von"] == "system" and letzte["text"].startswith("↩ Zurück an die KI – Kiste")


def test_chat_fehler_stoeren_den_auftrag_nicht(monkeypatch):
    p = _projekt()
    monkeypatch.setattr(chat, "schreiben", lambda *a, **k: (_ for _ in ()).throw(OSError("Platte voll")))
    a = auftraege.anlegen(p, {"titel": "Kiste"})
    assert auftraege.status_setzen(p, a["id"], "freigegeben")["status"] == "freigegeben"


def test_zusammengefuehrt_und_hinweis_ohne_statuswechsel():
    """BF1: „zusammengefuehrt“ erscheint als „Zusammengeführt“; Verlaufseinträge mit hinweis: true sind Notizen –
    kein neues „zurück“, kein Wunsch von Timo, nichts offen (live und bei der Übernahme)."""
    p = _projekt()
    a = auftraege.anlegen(p, {"titel": "Lok", "bereich": "b", "modell": "lok"})
    b = auftraege.anlegen(p, {"titel": "Lok v3", "bereich": "b", "modell": "lok"})
    auftraege.status_setzen(p, a["id"], "abnahme", "fertig")
    auftraege.status_setzen(p, b["id"], "zurueck", "Schornstein höher", arten=["form"])
    vor = len(chat.lesen(p))
    auftraege.zusammenfuehren(p, a["id"], b["id"], "Abnahme von v2 zurückgenommen – weiter in Auftrag Lok v3",
                              "Abnahme von v2 zurückgenommen: Der frühere Auftrag „Lok“ ist hier zusammengeführt")
    neu = chat.lesen(p)[vor:]
    assert len(neu) == 2
    assert neu[0]["text"].startswith("🔗 Zusammengeführt – Lok\nAbnahme von v2 zurückgenommen")
    assert neu[0]["status"] == "zusammengefuehrt" and neu[0]["von"] == "system"
    h = neu[1]
    assert h["von"] == "system" and h["art"] == "notiz" and "status" not in h and not h.get("braucht_antwort")
    assert h["text"].startswith("📝 Hinweis – Lok v3\n") and h["schluessel"] == f"verlauf:{b['id']}:1"
    assert [m["text"] for m in chat.offen(p)["an_ki"]] == ["Schornstein höher"]   # der Hinweis ist keine offene Frage
    # Übernahme eines alten Verlaufs mit Hinweis-Eintrag (Status „zurueck“ nur als damaliger Stand)
    chat.pfad(p).unlink()
    (chat.chat_dir(p) / chat.UEBERNAHME_DATEI).unlink(missing_ok=True)
    chat.uebernahme(p)
    ms = chat.lesen(p)
    hin = [m for m in ms if m["text"].startswith("📝 Hinweis")]
    assert len(hin) == 1 and hin[0]["von"] == "system" and hin[0]["art"] == "notiz"
    assert not any(m["von"] == "timo" and "zusammengeführt" in m["text"] for m in ms)
    assert any(m["text"].startswith("🔗 Zusammengeführt – Lok") for m in ms)


# ---------------------------------------------------------------------------------------------- Übernahme alter Verläufe
def _alter_verlauf(p: str) -> dict:
    """Auftrag mit Verlauf wie vor dem Chat: direkt in auftrag.json geschrieben (ohne Hooks)."""
    a = auftraege.anlegen(p, {"titel": "Alt", "bereich": "b", "modell": "alt", "beschreibung": "Altes Modell"})
    ordner = auftraege.ordner(p, a["id"])
    j = json.loads((ordner / "auftrag.json").read_text(encoding="utf-8"))
    j["erstellt"] = "2026-11-01T10:00:00+01:00"
    j["verlauf"] = [{"zeit": "2026-11-01T10:05:00+01:00", "status": "freigegeben", "notiz": "über MCP freigegeben"},
                    {"zeit": "2026-11-01T11:00:00+01:00", "status": "abnahme", "notiz": "fertig"},
                    {"zeit": "2026-11-02T09:00:00+01:00", "status": "zurueck", "notiz": "Dach flacher", "arten": ["form"]},
                    "kaputt"]
    j["status"] = "zurueck"
    (ordner / "auftrag.json").write_text(json.dumps(j), encoding="utf-8")
    return j


def test_uebernahme_ohne_verlust_und_ohne_duplikate():
    p = _projekt()
    j = _alter_verlauf(p)
    chat.pfad(p).unlink()                                              # Zustand vor dem Chat: keine chat.jsonl
    vorher = (auftraege.ordner(p, j["id"]) / "auftrag.json").read_bytes()
    assert chat.uebernahme_noetig(p)
    assert chat.uebernahme(p) == 4
    assert (auftraege.ordner(p, j["id"]) / "auftrag.json").read_bytes() == vorher   # Aufträge unverändert
    ms = chat.lesen(p)
    assert [m["zeit"] for m in ms] == ["2026-11-01T10:00:00+01:00", "2026-11-01T10:05:00+01:00",
                                       "2026-11-01T11:00:00+01:00", "2026-11-02T09:00:00+01:00"]
    assert ms[3]["von"] == "timo" and ms[3]["text"] == "Dach flacher" and "braucht_antwort" not in ms[3]
    assert chat.ungelesen(p) == 0 and chat.offen(p)["an_ki"] == []     # Geschichte: gelesen, nicht offen
    assert not chat.uebernahme_noetig(p)
    assert chat.uebernahme(p) == 0                                     # wiederholbar ohne Duplikate
    # neuer Live-Eintrag, dann noch einmal übernehmen: weiterhin kein Duplikat
    auftraege.status_setzen(p, j["id"], "in_arbeit", "automatisch abgeholt")
    assert chat.uebernahme(p) == 0
    assert len(chat.lesen(p)) == 5
    assert chat.uebernahme_alle() == {}                                # alle Projekte schon übernommen


def test_uebernahme_alle_beim_ersten_start():
    p1, p2 = _projekt("Eins"), _projekt("Zwei")
    _alter_verlauf(p1)
    for p in (p1, p2):
        chat.pfad(p).unlink(missing_ok=True)
    assert chat.uebernahme_alle() == {p1: 4, p2: 0}
    assert chat.uebernahme_alle() == {}


# ---------------------------------------------------------------------------------------------- Warten
def test_warten_kommt_bei_neuer_nachricht_zurueck():
    p = _projekt()
    chat.schreiben(p, "timo", "alt")

    def spaeter():
        time.sleep(0.3)
        chat.schreiben(p, "ki", "eigene Nachricht der KI zählt nicht")
        time.sleep(0.3)
        chat.schreiben(p, "timo", "neu")
    t = threading.Thread(target=spaeter)
    t0 = time.monotonic()
    t.start()
    erg = chat.warten([p], timeout=10, schlaf=0.05)
    t.join()
    assert not erg["timeout"] and [m["text"] for m in erg["neu"]] == ["neu"] and erg["neu"][0]["projekt"] == p
    assert 0.4 < time.monotonic() - t0 < 5
    assert erg["stand"][p] == 3
    erg2 = chat.warten([p], timeout=0.3, seit=erg["stand"], schlaf=0.05)
    assert erg2["timeout"] and erg2["neu"] == []
    erg3 = chat.warten([p], timeout=1, seit={p: 0}, schlaf=0.05)       # alter Lesezeiger: sofort alles Neue
    assert [m["text"] for m in erg3["neu"]] == ["alt", "neu"]


def test_warten_alle_chats_und_herzschlag(monkeypatch):
    p = _projekt()
    schlaege = []
    monkeypatch.setattr(time, "monotonic", time.monotonic)
    threading.Timer(0.3, lambda: chat.schreiben(None, "spiel", "Hallo aus dem Spiel")).start()
    erg = chat.warten(None, timeout=5, schlaf=0.05, herzschlag=lambda: schlaege.append(1))
    assert [(m["text"], m["projekt"] if "projekt" in m else None) for m in erg["neu"]] == [("Hallo aus dem Spiel", None)]
    assert set(erg["stand"]) == {"", p}


# ---------------------------------------------------------------------------------------------- KI-Verbindung
def test_herzschlag_und_status():
    assert ki_verbindung.status()["verbunden"] is False
    assert ki_verbindung.status()["text"].startswith("⚪ keine KI verbunden")
    ki_verbindung.melden(client="claude-code")                          # nur Werkzeuge, nicht angemeldet
    st = ki_verbindung.status()
    assert not st["verbunden"] and st["weitere"] == 1
    ki_verbindung.melden(name="Claude Code (Modellbau)", art="claude-code", modellbau=True)
    st = ki_verbindung.status()
    assert st["verbunden"] and st["text"].startswith("🟢 Claude Code (Modellbau) verbunden – zuletzt aktiv vor ")
    with pytest.raises(ValueError):
        ki_verbindung.melden(art="quatsch")
    # toter Prozess: nicht verbunden, aber „zuletzt“ bleibt sichtbar
    tot = ki_verbindung._datei(999999)
    tot.write_text(json.dumps({"pid": 999999, "name": "Alt", "modellbau": True, "zuletzt": "2026-01-01T00:00:00+01:00"}))
    assert any(s["pid"] == 999999 and not s["verbunden"] for s in ki_verbindung.sitzungen(aufraeumen=False))
    ki_verbindung.sitzungen()                                           # über 3 Tage alt: aufgeräumt
    assert not tot.exists()
    ki_verbindung.abmelden()
    assert ki_verbindung.status()["verbunden"] is False
    assert ki_verbindung.dauer_text(10) == "10 s" and ki_verbindung.dauer_text(125) == "2 Min."


def test_befehle_mit_leerzeichen_in_pfaden(tmp_path):
    b = ki_verbindung.befehle("/opt/mein python/bin/python", "/a b/mcp_server.py", "/w s/werkstatt")
    teile = shlex.split(b["claude"])
    assert teile[:5] == ["claude", "mcp", "add", "--scope", "user"]
    assert teile[5] == "knetomati" and teile[6:8] == ["--env", "KNETOMATI_WERKSTATT=/w s/werkstatt"]
    assert teile[8:] == ["--", "/opt/mein python/bin/python", "/a b/mcp_server.py"]
    assert shlex.split(b["codex"])[3:] == ["knetomati", "--env", "KNETOMATI_WERKSTATT=/w s/werkstatt", "--",
                                           "/opt/mein python/bin/python", "/a b/mcp_server.py"]
    import tomllib
    t = tomllib.loads(b["codex_toml"])["mcp_servers"]["knetomati"]
    assert t["command"] == "/opt/mein python/bin/python" and t["args"] == ["/a b/mcp_server.py"]
    assert t["env"] == {"KNETOMATI_WERKSTATT": "/w s/werkstatt"} and t["tool_timeout_sec"] >= 600
    std = ki_verbindung.befehle()
    assert std["server"].endswith("mcp_server.py") and Path(std["server"]).is_file() and std["python"]


def test_startauftrag(tmp_path, monkeypatch, werkstatt_tmp):
    monkeypatch.delenv("KNETOMATI_STARTAUFTRAG", raising=False)
    sa = ki_verbindung.startauftrag()
    assert not sa["da"] and sa["pfad"] == str(werkstatt_tmp.parent / "planung" / "modellbau_session.md")
    assert "fehlt" in sa["hinweis"] and "ki_anmelden" in sa["text"]
    eigene = tmp_path / "start.md"
    eigene.write_text("Mein Startauftrag", encoding="utf-8")
    assert ki_verbindung.startauftrag(eigene) == {"text": "Mein Startauftrag", "pfad": str(eigene), "da": True, "hinweis": ""}
    monkeypatch.setenv("KNETOMATI_STARTAUFTRAG", str(eigene))
    assert ki_verbindung.startauftrag()["da"]


def test_beispiel_startauftrag_ohne_namen():
    """Öffentliches Repo: der Beispiel-Startauftrag ist allgemein (keine Adressen, keine Pfade eines Rechners)."""
    text = ki_verbindung.BEISPIEL.read_text(encoding="utf-8").lower()
    for wort in ("@", "/home/", "/media/", "http"):
        assert wort not in text
    for werkzeug in ("ki_anmelden", "chat_offen", "chat_schreiben", "chat_warten"):
        assert werkzeug in text


# ---------------------------------------------------------------------------------------------- MCP-Werkzeuge
def _rpc(werkzeug, **args):
    return mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": werkzeug, "arguments": args}})["result"]


def _daten(r):
    return json.loads(r["content"][0]["text"])


def test_mcp_chat_werkzeuge(tmp_path):
    p = _projekt()
    n, vd = _modell_mit_version(p)
    wunsch = chat.schreiben(p, "timo", "Rohr länger", bezug={"bereich": "b", "modell": "rohr", "version": n},
                            bilder=[vd / "vorschau" / "ansicht_0.png"], art="wunsch")
    r = _daten(_rpc("ki_anmelden", name="Claude Code (Modellbau)", art="claude-code"))
    assert r["offen_an_ki"] == {p: 1} and r["angemeldet"]["modellbau"]
    assert ki_verbindung.status()["verbunden"]
    assert _rpc("ki_anmelden", name="x", art="quatsch").get("isError")
    # chat_offen: mit Bild der Stelle
    o = _rpc("chat_offen")
    d = _daten(o)
    assert [m["id"] for m in d[p]["an_ki"]] == [wunsch["id"]] and Path(d[p]["an_ki"][0]["bilder_pfade"][0]).is_file()
    assert any(t["type"] == "image" for t in o["content"])
    # antworten (mit Bild) → nicht mehr offen
    erg = _bild(tmp_path / "ergebnis.png", (400, 300))
    m = _daten(_rpc("chat_schreiben", projekt=p, text="Ist länger, v2 kommt", antwort_auf=[wunsch["id"]],
                    bezug={"bereich": "b", "modell": "rohr", "version": n}, bilder=[str(erg)]))
    assert m["von"] == "ki" and m["name"] == "Claude Code (Modellbau)" and m["bilder"]
    assert _daten(_rpc("chat_offen")) == {"hinweis": "Nichts offen."}
    # Rückfrage
    q = _daten(_rpc("chat_schreiben", projekt=p, text="Welche Farbe?", frage=True))
    assert _daten(_rpc("chat_offen", projekt=p, bilder=False))[p]["fragen_an_timo"][0]["id"] == q["id"]
    # lesen mit seit / Filter
    lr = _daten(_rpc("chat_lesen", projekt=p, seit=1))
    assert [x["text"] for x in lr["nachrichten"]] == ["Ist länger, v2 kommt", "Welche Farbe?"] and lr["letzte_nr"] == 3
    assert [x["text"] for x in _daten(_rpc("chat_lesen", projekt=p, von="timo"))["nachrichten"]] == ["Rohr länger"]
    assert any(t["type"] == "image" for t in _rpc("chat_lesen", projekt=p, bilder=True)["content"])
    # allgemeiner Chat ohne Projekt
    _rpc("chat_schreiben", text="Allgemeine Frage", von="spiel")
    assert _daten(_rpc("chat_lesen"))["nachrichten"][0]["von"] == "spiel"
    assert _rpc("chat_schreiben", text="").get("isError")
    assert _rpc("chat_schreiben", text="x", von="timo").get("isError")


def test_mcp_chat_warten(werkstatt_tmp):
    p = _projekt()
    st = _daten(_rpc("chat_warten", projekt=p, timeout=0.2))
    assert st["timeout"] and st["neu"] == []
    threading.Timer(0.3, lambda: chat.schreiben(p, "timo", "Bist du da?")).start()
    t0 = time.monotonic()
    erg = _daten(_rpc("chat_warten", timeout=10, seit=st["stand"]))
    assert not erg["timeout"] and erg["neu"][0]["text"] == "Bist du da?" and time.monotonic() - t0 < 5



def test_mcp_chat_warten_begrenzt_timeout(monkeypatch):
    gesehen = {}
    monkeypatch.setattr(chat, "warten", lambda liste, timeout, seit, herzschlag=None: gesehen.update(t=timeout) or
                        {"neu": [], "stand": {}, "timeout": True})
    _rpc("chat_warten", timeout=99999)
    assert gesehen["t"] == 900
    _rpc("chat_warten")
    assert gesehen["t"] == 50


def test_mcp_prozess_meldet_herzschlag_und_schreibt_als_ki(werkstatt_tmp):
    p = _projekt()
    a = auftraege.anlegen(p, {"titel": "Kiste", "bereich": "b", "modell": "kiste"})
    env = dict(os.environ, KNETOMATI_WERKSTATT=str(werkstatt_tmp))
    nachrichten = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"clientInfo": {"name": "codex-mcp-client"}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "ki_anmelden",
                                                                       "arguments": {"name": "Codex (Modellbau)", "art": "codex"}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "auftrag_bearbeitung",
                                                                       "arguments": {"projekt": p, "auftrag_id": a["id"], "wer": "Codex"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "chat_schreiben",
                                                                       "arguments": {"projekt": p, "text": "Bin dran"}}},
    ]
    pr = subprocess.Popen([sys.executable, str(PROG / "mcp_server.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
    for m in nachrichten:
        pr.stdin.write(json.dumps(m) + "\n")
        pr.stdin.flush()
        json.loads(pr.stdout.readline())
    st = ki_verbindung.status()                                         # Prozess läuft noch: verbunden
    assert st["verbunden"] and st["sitzung"]["art"] == "codex" and st["sitzung"]["name"] == "Codex (Modellbau)"
    pr.stdin.close()
    pr.wait(timeout=30)
    assert ki_verbindung.status()["verbunden"] is False                # sauber beendet: abgemeldet
    letzte = chat.lesen(p)[-1]
    assert letzte["von"] == "ki" and letzte["name"] == "Codex (Modellbau)" and letzte["text"] == "Bin dran"
