"""AU1: Ton kneten – Datenmodell, Messen, Regler, Aufnahme (Attrappe), Musik, Lieferung, MCP und die Ton-Welt.

Testtöne werden synthetisch erzeugt (numpy bzw. ffmpeg ``sine``); kein Mikrofon, keine echten Daten."""
from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

import numpy as np
import pytest

from tests.test_gui import fenster, warte, ws  # noqa: F401

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")


def _sinus(pfad: Path, sekunden=1.0, freq=440.0, pegel=0.5, rate=48000, stille=0.0) -> Path:
    from core.dienste import ton
    t = np.arange(int(sekunden * rate)) / rate
    a = (pegel * np.sin(2 * np.pi * freq * t)).astype("float32")
    if stille:
        z = np.zeros(int(stille * rate), dtype="float32")
        a = np.concatenate([z, a, z])
    return ton.wav_schreiben(pfad, a, rate)


@pytest.fixture
def projekt(tmp_path):
    from core.dienste import projekte
    return projekte.anlegen("Tonprobe", "godot")["id"]


# ---------------------------------------------------------------------------------------------- Kern
def test_messen_und_wellenform(tmp_path):
    from core.dienste import ton
    w = _sinus(tmp_path / "a.wav", 2.0, pegel=0.5)
    m = ton.messen(w)
    assert abs(m["laenge_s"] - 2.0) < 0.01
    assert m["lufs"] is not None and -12 < m["lufs"] < -6          # Sinus 0,5 ≈ −9 LUFS
    assert m["true_peak_dbtp"] is not None and m["true_peak_dbtp"] < 0
    png = ton.wellenform_png(w, tmp_path / "w.png", breite=300, hoehe=80)
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and (tmp_path / "w.png").is_file()
    assert ton.spektrogramm_png(w, 200, 100)[:4] == b"\x89PNG"
    h, lg = ton.huellkurve(w, 50)
    assert h.shape == (50, 2) and h.max() > 0.4 and abs(lg - 2.0) < 0.01


def test_regler_filterkette():
    from core.dienste import ton
    k, weg = ton.filterkette({}, 2.0)
    assert k == "anull" and weg == []
    k, weg = ton.filterkette({"lautstaerke_db": 6, "tonhoehe_hs": 3, "tempo": 1.25, "hoehen_db": 4, "tiefen_db": -3,
                              "hall": 40, "funk": 80, "einblenden_s": 0.2, "ausblenden_s": 0.3,
                              "trim_anfang_s": 0.1, "trim_ende_s": 0.2}, 2.0)
    for teil in ("atrim", "atempo", "rubberband", "bass", "treble", "highpass", "aecho", "volume=6.00dB", "afade=t=in",
                 "afade=t=out"):
        assert teil in k
    k, weg = ton.filterkette({"funk": 80, "hall": 30, "lautstaerke_db": 2}, 2.0, art="stimme", vorschau=False)
    assert "highpass" not in k and "aecho" not in k and "volume=2.00dB" in k and sorted(weg) == ["funk", "hall"]
    assert ton.regler_normal({"tempo": 9})["tempo"] == 2.0
    assert ton.regler_geaendert({"hall": 0, "funk": 5}) == {"funk": 5.0}


def test_ton_objekt_versionen_und_bearbeiten(projekt, tmp_path):
    from core.dienste import ton
    t = ton.anlegen(projekt, "Tür knarzt", "sfx", datei=_sinus(tmp_path / "q.wav", 1.5, pegel=0.3),
                    gruppe="tueren", aktion="oeffnen", bezug={"modell": "tuer_a", "clip": "Oeffnen"})
    assert t["id"] == "tuer_knarzt" and t["versionen"] == [1] and t["schluessel"] == "ton:tuer_knarzt"
    vd = ton.version_pfad(projekt, "ton:tuer_knarzt")
    man = ton.manifest_lesen(vd)
    assert man["master"] == {"format": "wav", "abtastrate": 48000, "bits": 24}
    assert ton.info(vd / "ton.wav")["bits"] == 24 and (vd / "vorschau" / "wellenform.png").is_file()
    assert man["bezug"]["clip"] == "Oeffnen" and man["status"] == "abnahme"
    erg = ton.bearbeiten(projekt, "tuer_knarzt", {"lautstaerke_db": -6, "trim_ende_s": 0.5, "ausblenden_s": 0.2})
    assert erg["version"] == 2 and erg["manifest"]["basis"] == 1
    assert erg["manifest"]["regler"] == {"lautstaerke_db": -6.0, "trim_ende_s": 0.5, "ausblenden_s": 0.2}
    assert abs(erg["manifest"]["messung"]["laenge_s"] - 1.0) < 0.02
    assert erg["manifest"]["messung"]["lufs"] < man["messung"]["lufs"] - 4
    l = ton.liste(projekt)
    assert l[0]["version"] == 2 and l[0]["art"] == "sfx"
    assert ton.liste(projekt, "musik") == []
    with pytest.raises(ValueError):
        ton.anlegen(projekt, "x", "laerm")


def test_stimme_trocken_und_freigabe_pflicht(projekt, tmp_path):
    from core.dienste import ton
    t = ton.anlegen(projekt, "Leitstelle 1", "stimme", datei=_sinus(tmp_path / "s.wav", 1.0, 300, 0.2),
                    rolle="Leitstelle", text="Zug fährt ein", line_id="probe.leitstelle.01")
    erg = ton.bearbeiten(projekt, t["id"], {"funk": 100, "hall": 50})
    man = erg["manifest"]
    assert sorted(man["nur_vorschau"]) == ["funk", "hall"] and "highpass" not in man["kette"]
    vor = ton.vorschau_rendern(projekt, t["id"], {"funk": 100}, tmp_path / "vor.wav")
    assert "highpass" in vor["kette"]
    assert any(p["punkt"] == "freigabe" and p["ok"] is False for p in man["pruefung"])
    with pytest.raises(PermissionError):
        ton.abnehmen(projekt, t["id"])
    ton.felder_setzen(projekt, t["id"], freigabe={"person": "Sprecher A", "einwilligung": True,
                                                  "verwendung": ["Spiel"], "umwandlung": True})
    ziel = Path(ton.abnehmen(projekt, t["id"])["pfad"])
    lman = json.loads((ziel / "manifest.json").read_text())
    assert lman["nutzungsrechte"]["freigabe"]["person"] == "Sprecher A"
    assert lman["lieferung"]["trocken"] is True and lman["lieferung"]["format"] == "wav"
    assert ton.info(ziel / lman["lieferung"]["datei"])["kanaele"] == 1


def test_lieferung_pfadvorlage_und_paket(projekt, tmp_path):
    from core.dienste import pakete, projekte, ton
    pd = projekte.projekt_pfad(projekt)
    with open(pd / "projekt.toml", "a", encoding="utf-8") as f:
        f.write('\n[ton]\ntrue_peak_max = -1.0\n[ton.pfade]\nsfx_kurz = "audio/{gruppe}/{id}_{aktion}_{nr}.{endung}"\n'
                '[ton.lieferung.sfx]\nformat = "ogg"\nabtastrate = 44100\nkanaele = 1\nqualitaet = 6\n')
    pr = ton.profil(projekt)
    assert pr["lieferung"]["sfx"]["abtastrate"] == 44100 and pr["pfade"]["sfx_kurz"].startswith("audio/")
    t = ton.anlegen(projekt, "Schritt", "sfx", datei=_sinus(tmp_path / "s.wav", 0.4, 900, 0.5),
                    gruppe="schritte", aktion="kies")
    ziel = Path(ton.abnehmen(projekt, t["id"])["pfad"])
    assert ziel.name == "ton_schritt_v1"
    datei = ziel / "audio" / "schritte" / "schritt_kies_01.ogg"
    assert datei.is_file()
    i = ton.info(datei)
    assert i["codec"] == "vorbis" and i["abtastrate"] == 44100 and i["kanaele"] == 1
    assert "audio/schritte/schritt_kies_01.ogg" in (ziel / "pruefsummen.sha256").read_text()
    z = pakete.zip_pfad(projekt, "ton_schritt", 1)
    assert z.is_file()
    erg = pakete.paket_pruefen(z)
    assert erg["ok"], erg
    with zipfile.ZipFile(z) as zf:
        pj = json.loads(zf.read("ton_schritt_v1/paket.json"))
    assert pj["ton"]["art"] == "sfx" and any(e["art"] == "ton" for e in pj["dateien"])
    assert ton.lade(projekt, t["id"])["status"] == "bereitgestellt"
    # Pfadvorlage: unbekannte Platzhalter bleiben leer, keine „..“
    assert ton.lieferpfad(None, {"ton": "x", "art": "sfx"}, "ogg") == "ton/sfx/x.ogg"


def test_musik_lizenz_pflicht_und_schleife(projekt, tmp_path):
    from core.dienste import ton
    q = tmp_path / "stueck.ogg"
    ton.kodieren(_sinus(tmp_path / "m.wav", 2.0, 220, 0.3), q, "musik", {"format": "ogg", "abtastrate": 44100})
    with pytest.raises(ValueError):
        ton.musik_hochladen(projekt, q, "")
    t = ton.musik_hochladen(projekt, q, "eigene Komposition", titel="Menü", stimmung="ruhig", bpm=90,
                            schleife={"start_s": 0.5, "ende_s": 1.5})
    man = t["manifest"]
    assert man["lizenz"] == "eigene Komposition" and man["bpm"] == 90
    assert man["schleife"]["loop_start_sample"] == 24000 and man["schleife"]["loop_end_sample"] == 72000
    assert any(p["punkt"] == "lizenz" and p["ok"] for p in man["pruefung"])
    assert (ton.ton_pfad(projekt, t["id"]) / "quellen" / "stueck.ogg").is_file()


def test_wuensche_nachbessern_chat_und_auftrag(projekt, tmp_path):
    from core.dienste import auftraege, chat, ton
    t = ton.anlegen(projekt, "Motor", "sfx", datei=_sinus(tmp_path / "m.wav", 2.0, 120, 0.4), klasse="maschine")
    w = ton.wunsch_hinzu(projekt, t["id"], "zu laut", zeit_s=1.2)
    assert w["nr"] == 1 and w["zeit_s"] == 1.2
    ton.wunsch_hinzu(projekt, t["id"], "mehr Brummen")
    erg = ton.nachbessern(projekt, t["id"])
    assert erg["nachrichten"] == 2
    a = auftraege.lade(projekt, erg["auftrag"])
    assert a["ziel"] == "ton" and a["modell"] == "ton:motor" and a["status"] == "zurueck"
    msgs = [m for m in chat.alle(projekt) if m.get("art") == "wunsch"]
    assert any("bei 1,2 s" in m["text"] for m in msgs) and all(m["bezug"]["modell"] == "ton:motor" for m in msgs)
    assert ton.manifest_lesen(ton.version_pfad(projekt, t["id"]))["status"] == "zurueck"
    assert ton.auftrag_zum_ton(projekt, "motor")["id"] == a["id"]
    ton.verwerfen(projekt, t["id"])
    assert ton.lade(projekt, t["id"])["status"] == "verworfen"


def test_aufnahme_attrappe_und_textvergleich(projekt, tmp_path):
    from core.dienste import ton

    class Strom:
        def __init__(self, rate, kanaele, cb):
            self.cb, self.rate = cb, rate

        def start(self):
            t = np.arange(self.rate) / self.rate
            a = np.concatenate([np.zeros(self.rate // 2), 0.3 * np.sin(2 * np.pi * 200 * t), np.zeros(self.rate // 2)])
            self.cb(a.astype("float32")[:, None], len(a), None, None)

        def stop(self):
            pass

        def close(self):
            pass

    auf = ton.Aufnahme(strom_fabrik=Strom)
    auf.start()
    assert auf.laeuft() and auf.pegel > 0.29
    roh = auf.stop()
    assert roh is not None and len(roh) == 96000
    w = ton.wav_schreiben(tmp_path / "roh.wav", roh)
    ton.zeilen_setzen(projekt, ton.zeilen_aus_text("probe.funk.01 | Funker | Achtung, Zug kommt"))
    z = ton.zeilen(projekt)[0]
    assert z["line_id"] == "probe.funk.01" and z["rolle"] == "Funker" and z["untertitel"] == "Achtung, Zug kommt"
    erg = ton.aufnahme_speichern(projekt, w, z, erkannt="Achtung Zug kommt")
    man = erg["manifest"]
    assert man["art"] == "stimme" and man["rolle"] == "Funker" and man["zielstimme"] == ""
    assert man["erkannt"]["passt"] and man["quelle"] == "aufnahme"
    assert man["messung"]["laenge_s"] < 1.6                       # Stille vorn und hinten weg
    assert "loudnorm" not in ton.AUFNAHME_KETTE
    assert ton.zeilen(projekt)[0]["ton"] == erg["ton"]
    v = ton.text_vergleich("Der Zug fährt ein", "Der Bus fährt ein")
    assert not v["passt"] and v["fehlt"] == ["zug"] and v["zuviel"] == ["bus"]


def test_beilage_ton_json():
    from core.dienste import ton
    gut = {"format": 1, "ereignisse": [
        {"id": "tuer_auf", "clip": "Oeffnen", "zeit_s": 0.1, "knoten": "Tuer", "dateien": ["audio/tuer_01.ogg"], "art": "einmal"},
        {"id": "motor", "zustand": "fahrt", "dateien": ["audio/m.ogg"], "art": "start", "loop_id": "m",
         "loop_start_sample": 0, "loop_end_sample": 4800, "sample_rate_hz": 48000}]}
    assert ton.beilage_pruefen(gut) == []
    schlecht = {"format": 1, "ereignisse": [{"id": "a", "art": "start", "dateien": ["/abs.ogg"]}]}
    f = ton.beilage_pruefen(schlecht)
    assert len(f) == 3


def test_auftrag_mit_ton_ziel(projekt):
    from core.dienste import auftraege, ton
    a = ton.auftrag_anlegen(projekt, "Kran quietscht", "sfx", "rostig, 2 s")
    assert a["ziel"] == "ton" and a["modell"].startswith("ton:")
    assert "ziel: ton" in auftraege.markdown(projekt, a["id"])
    assert ton.lade(projekt, a["modell"])["status"] == "text"


# ---------------------------------------------------------------------------------------------- MCP
def test_mcp_ton_werkzeuge(projekt, tmp_path):
    import mcp_server
    namen = {t["name"] for t in mcp_server.tools()}
    assert {"ton_liste", "ton_ansehen", "ton_bearbeiten", "ton_anlegen"} <= namen
    q = _sinus(tmp_path / "q.wav", 1.0)
    r = mcp_server.call_tool("ton_anlegen", {"projekt": projekt, "name": "Piep", "art": "sfx", "datei": str(q)})
    assert not r.get("isError"), r
    r = mcp_server.call_tool("ton_liste", {"projekt": projekt})
    assert json.loads(r["content"][0]["text"])[0]["id"] == "piep"
    r = mcp_server.call_tool("ton_ansehen", {"projekt": projekt, "ton": "ton:piep", "spektrogramm": True})
    assert [c["type"] for c in r["content"]] == ["text", "image", "image"]
    r = mcp_server.call_tool("ton_bearbeiten", {"projekt": projekt, "ton": "piep", "regler": {"lautstaerke_db": -3}})
    assert json.loads(r["content"][0]["text"])["version"] == 2
    r = mcp_server.call_tool("ton_anlegen", {"projekt": projekt, "art": "stimme", "text": "Bitte zurücktreten",
                                             "rolle": "Durchsage"})
    assert ton_zeilen(projekt)[0]["text"] == "Bitte zurücktreten"
    r = mcp_server.call_tool("ton_anlegen", {"projekt": projekt, "art": "sfx", "text": "Tür knarzt langsam", "name": "Tür"})
    assert json.loads(r["content"][0]["text"])["auftrag"]["ziel"] == "ton"
    assert not any(t["name"] == "ton_abnehmen" for t in mcp_server.tools())


def ton_zeilen(projekt):
    from core.dienste import ton
    return ton.zeilen(projekt)


# ---------------------------------------------------------------------------------------------- Oberfläche
def test_zwei_welten_umschalten(fenster):
    f = fenster
    assert f.welt == "3d"
    f.welt_setzen("ton")
    assert f.welt == "ton" and f.aktuelle_ansicht().startswith("ton_")
    assert f.nav["ton_uebersicht"].isVisibleTo(f) and not f.nav["werkstatt"].isVisibleTo(f)
    assert f.nav["chat"].isVisibleTo(f) and f.nav["einstellungen"].isVisibleTo(f)
    from app import merker
    assert merker.wert("welt") == "ton"
    f.zeige("werkstatt")                                   # Seite der anderen Welt: Welt wechselt mit
    assert f.welt == "3d" and f.nav["werkstatt"].isVisibleTo(f)
    for key in ("ton_uebersicht", "ton_detail", "ton_aufnahme", "ton_musik"):
        f.zeige(key)
        assert f.welt == "ton"


def test_ton_ansichten_mit_daten(fenster, tmp_path):
    from core.dienste import projekte, ton
    f = fenster
    pid = projekte.anlegen("Tonwelt", "godot")["id"]
    t = ton.anlegen(pid, "Glocke", "sfx", datei=_sinus(tmp_path / "g.wav", 1.0, 660, 0.3))
    f._projekte_laden()
    f.kontext.setze_projekt(pid)
    f.welt_setzen("ton")
    f.zeige("ton_uebersicht")
    ue = f.seiten["ton_uebersicht"]
    ue.neu()
    assert ue.anzahl() == 1
    f.ton_oeffnen(t["id"])
    det = f.seiten["ton_detail"]
    assert f.aktuelle_ansicht() == "ton_detail" and det.tid == t["id"]
    assert det.welle.laenge > 0.9
    det.welle.klick_bei(0.5)
    det.wunsch_text.setPlainText("hier zu schrill")
    det.wunsch_hinzufuegen()
    assert ton.wuensche(ton.version_pfad(pid, t["id"]))[0]["zeit_s"] == 0.5
    det.regler_setzen({"lautstaerke_db": -4})
    assert det.regler_werte()["lautstaerke_db"] == -4
    det.zuruecksetzen()
    assert det.regler_werte()["lautstaerke_db"] == 0
    assert f.chat_ziel() == ("ton", "ton:glocke", 1)
    f.zeige("ton_aufnahme")
    f.zeige("ton_musik")


class _StromAttrappe:
    """Ersatz für sounddevice.InputStream: liefert beim Start 1 s Ton (200 Hz) mit Stille davor und danach."""

    def __init__(self, rate, kanaele, cb):
        self.cb, self.rate = cb, rate

    def start(self):
        t = np.arange(self.rate) / self.rate
        a = np.concatenate([np.zeros(self.rate // 4), 0.3 * np.sin(2 * np.pi * 200 * t), np.zeros(self.rate // 4)])
        self.cb(a.astype("float32")[:, None], len(a), None, None)

    def stop(self):
        pass

    def close(self):
        pass


def test_aufnahme_ansicht_mit_attrappe(fenster):
    from core.dienste import projekte, ton
    f = fenster
    pid = projekte.anlegen("Aufnahmeprobe", "godot")["id"]
    f._projekte_laden()
    f.kontext.setze_projekt(pid)
    ton.zeilen_setzen(pid, [{"line_id": "probe.a.01", "rolle": "Funker", "text": "Achtung Zug kommt"}])
    f.zeige("ton_aufnahme")
    s = f.seiten["ton_aufnahme"]
    s.aufnahme_fabrik = _StromAttrappe
    s.transkribieren = lambda wav: "Achtung, Zug kommt"
    s.neu()
    s.sprecher.setText("Sprecher A")
    s.einv.setChecked(True)
    s.aufnahme_umschalten(0)
    assert s._aktiv == 0 and s._karten[0].b_auf.text() == "⏹ Stopp"
    s.aufnahme_umschalten(0)
    assert warte(lambda: s._aktiv is None and ton.liste(pid), 20)
    t = ton.liste(pid)[0]
    man = ton.lade(pid, t["id"])["manifest"]
    assert man["freigabe"]["person"] == "Sprecher A" and man["erkannt"]["passt"]
    assert ton.zeilen(pid)[0]["ton"] == t["id"]


def test_regler_vorschau_im_hintergrund(fenster, tmp_path):
    from core.dienste import projekte, ton
    f = fenster
    pid = projekte.anlegen("Reglerprobe", "godot")["id"]
    t = ton.anlegen(pid, "Summen", "sfx", datei=_sinus(tmp_path / "s.wav", 1.0, 330, 0.3))
    f._projekte_laden()
    f.kontext.setze_projekt(pid)
    f.ton_oeffnen(t["id"])
    det = f.seiten["ton_detail"]
    det.regler_setzen({"trim_ende_s": 0.5})
    assert det._entprellen.isActive()                         # entprellt, nicht sofort
    assert warte(lambda: det._vorschau is not None, 15)
    assert abs(det.welle.laenge - 0.5) < 0.05                 # Wellenform zeigt die Vorschau
    det.speichern()
    assert warte(lambda: det.version == 2, 15)
    assert ton.manifest_lesen(ton.version_pfad(pid, t["id"]))["regler"] == {"trim_ende_s": 0.5}


def test_keine_namen_und_pfade_im_ton_code():
    """Keine Spiel-/Projektnamen (Jahreszahl-Muster), Sitzungs-IDs oder Rechner-Pfade im Ton-Code (Muster ohne Namen)."""
    import re
    wurzel = Path(__file__).resolve().parents[1]
    dateien = [wurzel / "core/dienste/ton.py", wurzel / "core/dienste/ton_mcp.py", Path(__file__)]
    dateien += sorted((wurzel / "app/ui/ton").glob("*.py"))
    uuid = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
    jahr = re.compile(r"\b(19|20)\d\d\b")
    for p in dateien:
        text = p.read_text(encoding="utf-8")
        assert not uuid.search(text), p
        assert not jahr.search(text), p
        assert all("/" + w + "/" not in text for w in ("home", "media")), p
        assert "@" + "gmail" not in text and "msg" + "_" + "0" not in text, p
