import json
import subprocess
import sys
from pathlib import Path

import mcp_server
from core.dienste import feedback, projekte

PROG = Path(__file__).resolve().parent.parent


def rpc(methode, params=None, id=1):
    return mcp_server.handle({"jsonrpc": "2.0", "id": id, "method": methode, "params": params or {}})


def aufruf(name, **args):
    r = rpc("tools/call", {"name": name, "arguments": args})["result"]
    return r


def daten(r):
    return json.loads(r["content"][0]["text"])


def test_initialize_und_liste():
    r = rpc("initialize", {"protocolVersion": "2025-06-18"})["result"]
    assert r["serverInfo"]["name"] == "knetomati" and "tools" in r["capabilities"]
    assert mcp_server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    namen = {t["name"] for t in rpc("tools/list")["result"]["tools"]}
    assert namen == {"projekte", "projekt_baum", "auftraege", "auftrag_anlegen", "auftrag_lesen", "modell_info",
                     "lieferungen", "spiel_verbindung", "kneten", "modell_lesen", "auftrag_freigeben",
                     "bild_bearbeitet_ablegen", "markierung_erledigt", "version_bewerten", "feedback_liste", "feedback_holen", "feedback_status",
                     "baugruppen_wissen", "baugruppe_bauen", "freilauf_pruefen", "gelenke_lesen", "bewegung_pruefen",
                     "rundum_ansehen", "rundum_ansicht_ausschneiden", "rundum_als_quelle",
                     "wach_halten", "wach_freigeben", "nachtbetrieb_status", "auftrag_bearbeitung",
                     "schaden_erzeugen", "zustaende_pruefen", "grundriss_pruefen",
                     "paket_bauen", "pakete_exportieren", "paket_pruefen",
                     "ki_anmelden", "chat_lesen", "chat_schreiben", "chat_offen", "chat_warten", "runde_lesen",
                     "ton_liste", "ton_ansehen", "ton_bearbeiten", "ton_anlegen",
                     "ton_stimmen", "ton_stimme_erfinden", "ton_umwandeln", "ton_sprechen",
                     "ton_erzeugen", "ton_an_clip",
                     "rezepte_suchen", "rezept_holen", "rezept_anlegen", "rezept_vorbild",
                     "bauplan_ablegen", "bauplan_nachtragen", "bauplan_lesen",
                     "aenderungen_ablegen"}
    assert not any("abnehm" in n for n in namen)
    assert "error" in rpc("quatsch")


def test_werkzeuge():
    assert daten(aufruf("projekte")) == []
    pid = projekte.anlegen("Spiel", "godot")["id"]
    assert daten(aufruf("projekte"))[0]["id"] == pid
    a = daten(aufruf("auftrag_anlegen", projekt=pid, titel="Axt", bereich="waffen",
                     masse=[{"was": "hoehe", "wert": 90, "einheit": "cm"}]))
    assert a["status"] == "eingang" and a["absender"] == "claude"
    assert daten(aufruf("auftraege", projekt=pid, status="eingang"))[0]["id"] == "axt"
    lesen = daten(aufruf("auftrag_lesen", projekt=pid, auftrag="axt"))
    assert "## Maße" in lesen["markdown"]
    b = projekte.bereich_anlegen(pid, "waffen")
    m = projekte.modell_anlegen(pid, b, "Axt")
    info = daten(aufruf("modell_info", projekt=pid, bereich=b, modell=m))
    assert info["modell"]["id"] == m and info["versionen"] == []
    assert daten(aufruf("lieferungen", projekt=pid)) == []
    assert daten(aufruf("projekt_baum", projekt=pid))["bereiche"][0]["modelle"][0]["id"] == m


def test_fehler_und_feedback():
    r = aufruf("projekt_baum", projekt="gibtsnicht")
    assert r["isError"]
    assert aufruf("projekt_baum")["isError"]
    assert aufruf("nixda")["isError"]
    fid = feedback.senden("idee", "Mehr Orange", b"\x89PNG\r\n", "")
    assert daten(aufruf("feedback_liste"))[0]["id"] == fid
    h = aufruf("feedback_holen", id=fid)
    assert h["content"][1]["type"] == "image"
    s = daten(aufruf("feedback_status", id=fid, status="in_bearbeitung"))
    assert s["status"] == "in_bearbeitung"


def test_stdio_prozess(werkstatt_tmp):
    import os
    env = dict(os.environ, KNETOMATI_WERKSTATT=str(werkstatt_tmp))
    eingabe = "\n".join(json.dumps(m) for m in [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "projekte", "arguments": {}}},
    ]) + "\n"
    p = subprocess.run([sys.executable, str(PROG / "mcp_server.py")], input=eingabe, capture_output=True,
                       text=True, env=env, timeout=30)
    zeilen = [json.loads(z) for z in p.stdout.splitlines()]
    assert [z["id"] for z in zeilen] == [1, 2]
    assert json.loads(zeilen[1]["result"]["content"][0]["text"]) == []


def test_kneten(tmp_path):
    bild = tmp_path / "Mein Stuhl.png"
    bild.write_bytes(b"png")
    r = daten(aufruf("kneten", bild=str(bild), anweisung="aus Holz"))
    assert r["projekt"] == "schnelltests" and r["bereich"] == "allgemein" and r["modell"] == "mein_stuhl"
    assert "automatisch ab" in r["hinweis"]
    a = daten(aufruf("auftrag_lesen", projekt=r["projekt"], auftrag=r["auftrag"]))["auftrag"]
    assert a["status"] == "freigegeben" and a["weg"] == "ki" and a["beschreibung"] == "aus Holz"
    assert a["masse"] == [] and a["max_dreiecke"] is None and a["anhaenge"] == ["Mein Stuhl.png"]
    md = projekte.modell_pfad(r["projekt"], r["bereich"], r["modell"])
    assert (md / "quellen" / "Mein Stuhl.png").is_file()
    r2 = daten(aufruf("kneten", bild=str(bild)))
    assert r2["projekt"] == "schnelltests" and r2["modell"] == "mein_stuhl_2"
    assert len(projekte.liste()) == 1
    assert aufruf("kneten", bild=str(tmp_path / "nix.png"))["isError"]


def test_kneten_mit_qualitaet_dreiecken_und_massen(tmp_path):
    bild = tmp_path / "Mauer.png"
    bild.write_bytes(b"png")
    masse = [{"was": "breite", "wert": 2.1, "einheit": "m", "art": "genau"},
             {"was": "tiefe", "wert": 8, "einheit": "m", "art": "genau"}]
    r = daten(aufruf("kneten", bild=str(bild), qualitaet="schnell", max_dreiecke=1500, masse=masse))
    a = daten(aufruf("auftrag_lesen", projekt=r["projekt"], auftrag=r["auftrag"]))["auftrag"]
    assert a["status"] == "freigegeben" and [m["was"] for m in a["masse"]] == ["breite", "tiefe"] and a["max_dreiecke"] == 1500
    e = projekte.modell_lade(r["projekt"], r["bereich"], r["modell"])["einstellungen"]
    assert e["aufloesung"] == 512 and e["max_dreiecke"] == 1500


def test_vorbereitung_komplett(tmp_path):
    from PIL import Image
    from core.dienste import _datei, versionen
    from tests.test_kern import mini_glb
    pid = projekte.anlegen("Spiel", "godot")["id"]
    b = projekte.bereich_anlegen(pid, "Waffen")
    m = projekte.modell_anlegen(pid, b, "Axt")
    bild = tmp_path / "axt.png"
    Image.new("RGB", (2000, 1000), "red").save(bild)
    from core.dienste import import_dateien, auftraege
    import_dateien.importieren(pid, b, m, bild, "ki_eingabe")
    md = projekte.modell_pfad(pid, b, m)
    _datei.json_schreiben(md / "quellen" / "axt.png.markierungen.json",
                          [{"nr": 1, "form": "rechteck", "x": .1, "y": .1, "b": .2, "h": .2, "text": "Kante", "erstellt": "x"}])
    projekte.modell_speichern(pid, b, m, {"einstellungen": {"aufloesung": 1024}, "anweisung": "schärfer"})
    auftraege.anlegen(pid, {"titel": "Axt", "bereich": b, "modell": m, "max_dreiecke": 500,
                            "masse": [{"was": "hoehe", "wert": 2, "einheit": "m"}]})
    n, vp = projekte.neue_version(pid, b, m)
    mini_glb(vp / "modell.glb", dreiecke=10, masse=(1, 2, 1))
    Image.new("RGB", (50, 50), "blue").save(vp / "vorschau" / "a.png")
    versionen.manifest_schreiben(vp, {"lizenz": {"art": "eigen"}, "status": "abnahme"})
    versionen.markierung_hinzu(vp, "Loch", [0, 0, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})

    r = aufruf("modell_lesen", projekt=pid, bereich=b, modell=m)
    info = json.loads(r["content"][0]["text"])
    assert info["einstellungen"] == {"aufloesung": 1024} and info["anweisung"] == "schärfer"
    assert info["quellen"][0]["markierungen"][0]["text"] == "Kante"
    assert Path(info["quellen"][0]["pfad"]).is_absolute()
    assert info["versionen"][0]["markierungen"][0]["nr"] == 1 and info["versionen"][0]["vorschau"]
    bilder = [c for c in r["content"] if c["type"] == "image"]
    assert len(bilder) == 2
    import base64, io
    assert max(Image.open(io.BytesIO(base64.b64decode(bilder[0]["data"]))).size) <= 1024

    neu = tmp_path / "axt_besser.png"
    Image.new("RGB", (100, 100), "green").save(neu)
    e = daten(aufruf("bild_bearbeitet_ablegen", projekt=pid, bereich=b, modell=m, pfad=str(neu), notiz="Kontrast"))
    assert e["art"] == "ki_eingabe" and e["notiz"] == "Kontrast"
    assert projekte.modell_lade(pid, b, m)["eingabe"] == "axt_besser.png"

    assert daten(aufruf("markierung_erledigt", projekt=pid, bereich=b, modell=m, nr=1, notiz="ok"))["art"] == "bild"
    assert daten(aufruf("markierung_erledigt", projekt=pid, bereich=b, modell=m, nr=1, version=1))["art"] == "3d"
    assert versionen.markierungen_lesen(vp)[0]["erledigt"] is True
    assert json.loads((md / "quellen" / "axt.png.markierungen.json").read_text())[0]["erledigt"] is True
    assert aufruf("markierung_erledigt", projekt=pid, bereich=b, modell=m, nr=9)["isError"]

    bew = daten(aufruf("version_bewerten", projekt=pid, bereich=b, modell=m))
    assert bew["version"] == 1 and bew["auftrag"] == "axt" and bew["pruefliste"]
    assert all(x["ok"] for x in bew["pruefliste"]), bew

    f = daten(aufruf("auftrag_freigeben", projekt=pid, auftrag_id="axt",
                     einstellungen={"max_dreiecke": 900}, anweisung="neu"))
    assert f["status"] == "freigegeben" and f["beschreibung"] == "neu"
    mj = projekte.modell_lade(pid, b, m)
    assert mj["einstellungen"] == {"aufloesung": 1024, "max_dreiecke": 900} and mj["anweisung"] == "neu"


def test_wach_sperren_per_mcp(werkstatt_tmp):
    r = daten(aufruf("wach_halten", wer="FZ6", bis=30))
    assert r["gilt"] and r["pid"] > 0 and (werkstatt_tmp / "wach" / "FZ6.json").is_file()
    st = daten(aufruf("nachtbetrieb_status"))
    assert st["an"] is False and "1 Wach-Sperre (FZ6)" in st["wartet_auf"]
    assert st["ausschalten_gesperrt"]                       # Temp-Werkstatt: hier wird nie ausgeschaltet
    assert daten(aufruf("wach_freigeben", wer="FZ6"))["freigegeben"] is True
    assert daten(aufruf("nachtbetrieb_status"))["wartet_auf"] == "alles fertig"
    assert aufruf("wach_halten", wer="x", bis="morgen früh").get("isError")
