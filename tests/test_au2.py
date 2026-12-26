"""AU2: Stimmen – Zielstimmen mit Einwilligung, Stimmumwandlung (Seed-VC), Sprechenlassen (Qwen3-TTS), Entrauschen,
GPU-Sperre, MCP und die Oberfläche.

Alle Töne sind synthetisch (numpy-Sinus). Seed-VC, Qwen3-TTS und deep-filter sind durch kleine Attrappen ersetzt, die
als echte Unterprozesse laufen (eigene „python“-Startdatei je Werkzeug) – so wird der Prozessweg samt Abbrechen und
GPU-Sperre geprüft, ohne GPU und ohne Modelle. Die GPU-Sperre zeigt auf eine Datei im Testordner."""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from tests.test_gui import fenster, warte, ws  # noqa: F401

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")

PROG = Path(__file__).resolve().parent.parent

# Attrappe Seed-VC: kopiert --source nach --output (leiser), protokolliert Aufruf und ob die GPU-Sperre gesetzt war.
SEEDVC_STUB = r'''
import os, sys, json, time, subprocess
a = sys.argv[1:]
if a and a[0].endswith("inference.py"):
    a = a[1:]
arg = {a[i]: a[i + 1] for i in range(0, len(a) - 1, 2)}
log = os.environ.get("AU2_STUB_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps({"werkzeug": "seedvc", "arg": arg, "cwd": os.getcwd(),
                            "sperre": os.path.exists(os.environ.get("KNETOMATI_GPU_SPERRE", "")),
                            "offline": os.environ.get("HF_HUB_OFFLINE")}) + "\n")
schlaf = float(os.environ.get("AU2_STUB_SCHLAF") or 0)
if schlaf:
    time.sleep(schlaf)
if os.environ.get("AU2_STUB_FEHLER"):
    print("CUDA out of memory (Attrappe)")
    sys.exit(3)
os.makedirs(arg["--output"], exist_ok=True)
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", arg["--source"], "-af", "volume=0.8",
                os.path.join(arg["--output"], "vc_quelle_ziel_1.0_x.wav")], check=True)
'''

# Attrappe Qwen3-TTS: liest den Auftrag (2. Argument) und schreibt je Zeile 6 s Sinus.
QWEN_STUB = r'''
import os, sys, json, subprocess
job = json.load(open(sys.argv[2]))
log = os.environ.get("AU2_STUB_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps({"werkzeug": "qwen", "job": job, "skript": os.path.basename(sys.argv[1]),
                            "sperre": os.path.exists(os.environ.get("KNETOMATI_GPU_SPERRE", ""))}) + "\n")
for a in job["auftraege"]:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=6", "-ar", "24000",
                    a["ziel"]], check=True)
'''

# Attrappe deep-filter: „deep-filter -D -o <ordner> <datei>“ kopiert die Datei in den Ordner.
DF_STUB = """#!/bin/sh
while [ $# -gt 1 ]; do case "$1" in -o) aus="$2"; shift 2;; *) shift;; esac; done
mkdir -p "$aus" && cp "$1" "$aus/$(basename "$1")"
"""


def _sinus(pfad: Path, sekunden=1.0, freq=440.0, pegel=0.3, rate=48000) -> Path:
    from core.dienste import ton
    t = np.arange(int(sekunden * rate)) / rate
    return ton.wav_schreiben(pfad, (pegel * np.sin(2 * np.pi * freq * t)).astype("float32"), rate)


def _python_starter(ziel: Path, stub: Path):
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{stub}" "$@"\n')
    ziel.chmod(ziel.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def werkzeuge(tmp_path, monkeypatch):
    """Attrappen für Seed-VC, Qwen3-TTS und deep-filter; GPU gilt als frei, Sperre im Testordner."""
    from core.dienste import stimmen
    w = tmp_path / "werkzeuge"
    sv = w / "seedvc"
    (sv / "examples" / "reference").mkdir(parents=True)
    (sv / "inference.py").write_text("# Attrappe\n")
    (w / "stub_seedvc.py").write_text(SEEDVC_STUB)
    _python_starter(sv / ".venv" / "bin" / "python", w / "stub_seedvc.py")
    qw = w / "qwentts"
    (qw / "modelle" / "Modell").mkdir(parents=True)
    (qw / "modelle" / "Modell" / "config.json").write_text("{}")
    (w / "stub_qwen.py").write_text(QWEN_STUB)
    _python_starter(qw / ".venv" / "bin" / "python", w / "stub_qwen.py")
    df = w / "deep-filter"
    df.write_text(DF_STUB)
    df.chmod(0o755)
    monkeypatch.setenv("KNETOMATI_SEEDVC", str(sv))
    monkeypatch.setenv("KNETOMATI_QWENTTS", str(qw))
    monkeypatch.setenv("KNETOMATI_QWEN_MODELL", str(qw / "modelle" / "Modell"))
    monkeypatch.setenv("KNETOMATI_DEEPFILTER", str(df))
    monkeypatch.setenv("KNETOMATI_GPU_SPERRE", str(tmp_path / "gpu.lock"))
    monkeypatch.setenv("AU2_STUB_LOG", str(tmp_path / "stub.log"))
    monkeypatch.setattr(stimmen, "comfy_laeuft", lambda: False)
    monkeypatch.setattr(stimmen, "_gpu_fremde", lambda: [])
    stimmen._BEISPIELE.clear()
    return {"dir": w, "seedvc": sv, "log": tmp_path / "stub.log", "sperre": tmp_path / "gpu.lock"}


def _log(w) -> list[dict]:
    p = w["log"]
    return [json.loads(z) for z in p.read_text().splitlines()] if p.is_file() else []


@pytest.fixture
def projekt():
    from core.dienste import projekte
    return projekte.anlegen("Stimmprobe", "godot")["id"]


EINW = {"person": "Testperson A", "datum": "2026-12-26", "zweck": "Zielstimme im Testprojekt", "erteilt": True}


def _aufnahme(projekt, tmp_path, freigabe=True):
    from core.dienste import ton
    roh = _sinus(tmp_path / "roh.wav", 1.5, 200)
    fr = {"person": "Sprecher", "einwilligung": True, "umwandlung": True, "verwendung": ["Spiel"]} if freigabe else None
    return ton.aufnahme_speichern(projekt, roh, {"line_id": "probe.funk.01", "rolle": "Funker", "text": "Zug kommt"}, fr)


def _personenstimme(projekt, tmp_path, ort="projekt", name="Anna"):
    from core.dienste import stimmen
    return stimmen.stimme_aus_datei(projekt, _sinus(tmp_path / f"ref_{name}.wav", 8.0, 180), name, EINW, ort)


# ---------------------------------------------------------------------------------------------- Werkzeuge fehlen
def test_werkzeuge_fehlen_freundlich(projekt, tmp_path, monkeypatch):
    from core.dienste import stimmen
    import mcp_server
    st = stimmen.werkzeug_status()
    assert not st["seedvc"]["ok"] and "Seed-VC" in st["seedvc"]["text"]
    assert not st["qwentts"]["ok"] and not st["deep_filter"]["ok"]
    _aufnahme(projekt, tmp_path)
    s = _personenstimme(projekt, tmp_path)
    with pytest.raises(stimmen.WerkzeugFehlt, match="Seed-VC"):
        stimmen.umwandeln(projekt, "probe_funk_01", s["ref"])
    r = mcp_server.call_tool("ton_umwandeln", {"projekt": projekt, "ton": "probe_funk_01", "stimme": s["ref"]})
    assert r.get("isError") and "Seed-VC" in r["content"][0]["text"] and "Traceback" not in r["content"][0]["text"]
    with pytest.raises(stimmen.WerkzeugFehlt, match="Qwen"):
        stimmen.stimme_synthetisch(projekt, "Robo", "metallische Roboterstimme")


def test_werkzeug_pfade_einstellbar(tmp_path):
    from core.dienste import stimmen
    (tmp_path / "sv" / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / "sv" / "inference.py").write_text("")
    (tmp_path / "sv" / ".venv" / "bin" / "python").write_text("")
    stimmen.werkzeuge_setzen(seedvc=str(tmp_path / "sv"), entrauschen=False)
    assert stimmen.werkzeuge()["seedvc"] == str(tmp_path / "sv") and stimmen.werkzeuge()["entrauschen"] is False
    assert stimmen.werkzeug_status()["seedvc"]["ok"]
    stimmen.werkzeuge_setzen(seedvc="")
    assert not stimmen.werkzeug_status()["seedvc"]["ok"]


# ---------------------------------------------------------------------------------------------- Zielstimmen
def test_personenstimme_braucht_einwilligung(projekt, tmp_path, werkzeuge):
    from core.dienste import stimmen, ton
    ref = _sinus(tmp_path / "ref.wav", 8.0)
    with pytest.raises(stimmen.NichtErlaubt):
        stimmen.stimme_aus_datei(projekt, ref, "Ohne", {"person": "X", "datum": "2026-12-26", "zweck": "Spiel"})
    with pytest.raises(stimmen.NichtErlaubt):
        stimmen.stimme_aus_datei(projekt, ref, "Ohne", {**EINW, "zweck": ""})
    with pytest.raises(ValueError, match="mindestens"):
        stimmen.stimme_aus_datei(projekt, _sinus(tmp_path / "kurz.wav", 3.0), "Kurz", EINW)
    assert stimmen.stimmen_liste(projekt) == []
    s = stimmen.stimme_aus_datei(projekt, _sinus(tmp_path / "lang.wav", 34.0), "Lang", EINW)
    assert s["verwendbar"] and s["art"] == "person" and s["gekuerzt"] and abs(s["referenz_laenge_s"] - 30) < 0.1
    assert Path(s["referenz_pfad"]).is_relative_to(ton.wurzel(projekt))
    g = _personenstimme(projekt, tmp_path, "global", "Bert")
    assert g["ref"] == "global:bert" and g["ort"] == "global"
    assert [x["ref"] for x in stimmen.stimmen_liste(projekt)] == ["lang", "global:bert"]
    from core.dienste import projekte
    anderes = projekte.anlegen("Anderes", "godot")["id"]
    assert [x["ref"] for x in stimmen.stimmen_liste(anderes)] == ["global:bert"]
    # Widerruf sperrt die Stimme
    w = stimmen.einwilligung_setzen(projekt, "lang", {**EINW, "widerrufen": "2026-12-27"})
    assert not w["verwendbar"] and "widerrufen" in w["grund"]
    with pytest.raises(stimmen.NichtErlaubt, match="nicht verwendbar"):
        stimmen.umwandeln(projekt, "egal", "lang")
    stimmen.stimme_loeschen(projekt, "lang")
    assert [x["ref"] for x in stimmen.stimmen_liste(projekt)] == ["global:bert"]


def test_beispielstimmen_tabu(projekt, tmp_path, werkzeuge):
    from core.dienste import stimmen
    bsp = _sinus(werkzeuge["seedvc"] / "examples" / "reference" / "fremd.wav", 8.0, 333)
    with pytest.raises(stimmen.NichtErlaubt, match="Beispiel"):
        stimmen.stimme_aus_datei(projekt, bsp, "Fremd", EINW)
    kopie = tmp_path / "harmlos.wav"
    shutil.copyfile(bsp, kopie)
    stimmen._BEISPIELE.clear()
    with pytest.raises(stimmen.NichtErlaubt, match="Beispiel"):
        stimmen.stimme_aus_datei(projekt, kopie, "Fremd", EINW)
    assert stimmen.stimmen_liste(projekt) == []
    # eine Stimme, deren Referenz nachträglich einer Beispieldatei gleicht, ist gesperrt
    s = _personenstimme(projekt, tmp_path)
    sd = Path(s["referenz_pfad"]).parent
    j = json.loads((sd / "stimme.json").read_text())
    j["referenz_sha256"] = stimmen.d.sha256_datei(bsp)
    (sd / "stimme.json").write_text(json.dumps(j))
    assert not stimmen.stimme_lade(projekt, s["ref"])["verwendbar"]


# ---------------------------------------------------------------------------------------------- Umwandeln
def test_umwandeln_neue_version_original_bleibt(projekt, tmp_path, werkzeuge):
    from core.dienste import stimmen, ton
    _aufnahme(projekt, tmp_path)
    tid = "probe_funk_01"
    sha_v1 = ton.manifest_lesen(ton.version_pfad(projekt, tid, 1))["dateien"]["ton.wav"]
    s = _personenstimme(projekt, tmp_path)
    erg = stimmen.umwandeln(projekt, tid, s["ref"], diffusion_steps=12, cfg_rate=0.55, tonhoehe_hs=-3)
    assert erg["version"] == 2
    man = erg["manifest"]
    assert man["quelle"] == "umwandlung" and man["basis"] == 1 and man["zielstimme"] == "anna"
    assert man["umwandlung"]["parameter"] == {"diffusion_steps": 12, "cfg_rate": 0.55, "tonhoehe_hs": -3}
    assert man["umwandlung"]["lizenz"].startswith("GPL") and man["stimme_herkunft"]["einwilligung"]["person"] == "Testperson A"
    assert {p["punkt"]: p["ok"] for p in man["pruefung"]}["zielstimme"] is True
    assert ton.manifest_lesen(ton.version_pfad(projekt, tid, 1))["dateien"]["ton.wav"] == sha_v1   # Original unverändert
    assert ton.lade(projekt, tid)["zielstimme"] == "anna"
    aufruf = [x for x in _log(werkzeuge) if x["werkzeug"] == "seedvc"][-1]
    assert aufruf["arg"]["--diffusion-steps"] == "12" and aufruf["arg"]["--inference-cfg-rate"] == "0.550"
    assert aufruf["sperre"] is True and aufruf["offline"] == "1" and aufruf["cwd"] == str(werkzeuge["seedvc"])
    assert not werkzeuge["sperre"].exists()                     # Sperre nach dem Lauf wieder weg
    # Widerruf nach der Umwandlung: Prüfung schlägt an, Abnehmen verweigert
    stimmen.einwilligung_setzen(projekt, "anna", {**EINW, "widerrufen": "2026-12-27"})
    p = {x["punkt"]: x for x in ton.pruefung(projekt, man)}
    assert p["zielstimme"]["ok"] is False
    with pytest.raises(PermissionError, match="widerrufen"):
        ton.abnehmen(projekt, tid, 2)


def test_umwandeln_lieferung_mit_zielstimme(projekt, tmp_path, werkzeuge):
    from core.dienste import stimmen, ton
    _aufnahme(projekt, tmp_path, freigabe=False)
    s = _personenstimme(projekt, tmp_path)
    stimmen.umwandeln(projekt, "probe_funk_01", s["ref"], diffusion_steps=5)
    with pytest.raises(PermissionError, match="Freigabe"):
        ton.abnehmen(projekt, "probe_funk_01", 2)
    ton.felder_setzen(projekt, "probe_funk_01", 2, freigabe={"person": "Sprecher", "einwilligung": True,
                                                             "umwandlung": False, "verwendung": ["Spiel"]})
    with pytest.raises(PermissionError, match="Umwandlung"):
        ton.abnehmen(projekt, "probe_funk_01", 2)
    ton.felder_setzen(projekt, "probe_funk_01", 2, freigabe={"person": "Sprecher", "einwilligung": True,
                                                             "umwandlung": True, "verwendung": ["Spiel"]})
    erg = ton.abnehmen(projekt, "probe_funk_01", 2)
    lman = json.loads((Path(erg["pfad"]) / "manifest.json").read_text())
    assert lman["nutzungsrechte"]["zielstimme"]["einwilligung"]["zweck"] == EINW["zweck"]
    assert lman["herkunft"]["quelle"] == "umwandlung" and lman["herkunft"]["umwandlung"]["werkzeug"] == "Seed-VC"


def test_gpu_belegt_warten_und_abbrechen(projekt, tmp_path, werkzeuge, monkeypatch):
    from core.dienste import stimmen, ton
    _aufnahme(projekt, tmp_path)
    s = _personenstimme(projekt, tmp_path)
    fremd = {"wer": "jemand anderes", "seit": "2026-12-26T10:00:00"}
    werkzeuge["sperre"].write_text(json.dumps(fremd))
    with pytest.raises(stimmen.GpuBelegt, match="jemand anderes"):
        stimmen.umwandeln(projekt, "probe_funk_01", s["ref"], lauf=stimmen.Lauf(max_warten_s=0))
    assert json.loads(werkzeuge["sperre"].read_text()) == fremd           # fremde Sperre bleibt unangetastet
    monkeypatch.setattr(stimmen, "WARTE_TAKT_S", 0.05)
    lauf = stimmen.Lauf()
    threading.Timer(0.3, lauf.abbrechen).start()
    with pytest.raises(stimmen.Abgebrochen):
        stimmen.umwandeln(projekt, "probe_funk_01", s["ref"], lauf=lauf)
    assert "Wartet auf die GPU" in lauf.text and lauf.wartet
    werkzeuge["sperre"].unlink()
    monkeypatch.setattr(stimmen, "comfy_laeuft", lambda: True)
    with pytest.raises(stimmen.GpuBelegt, match="ComfyUI"):
        stimmen.umwandeln(projekt, "probe_funk_01", s["ref"], lauf=stimmen.Lauf(max_warten_s=0))
    monkeypatch.setattr(stimmen, "comfy_laeuft", lambda: False)
    monkeypatch.setattr(stimmen, "_gpu_fremde", lambda: [{"pid": 1, "name": "/x/python", "mb": 6000}])
    with pytest.raises(stimmen.GpuBelegt, match="6000 MB"):
        stimmen.umwandeln(projekt, "probe_funk_01", s["ref"], lauf=stimmen.Lauf(max_warten_s=0))
    assert ton.lade(projekt, "probe_funk_01")["versionen"] == [1]


def test_abbrechen_beendet_eigenen_prozess(projekt, tmp_path, werkzeuge, monkeypatch):
    from core.dienste import stimmen, ton
    _aufnahme(projekt, tmp_path)
    s = _personenstimme(projekt, tmp_path)
    monkeypatch.setenv("AU2_STUB_SCHLAF", "30")
    lauf = stimmen.Lauf()
    fehler = []

    def arbeit():
        try:
            stimmen.umwandeln(projekt, "probe_funk_01", s["ref"], lauf=lauf)
        except Exception as e:  # noqa: BLE001
            fehler.append(e)
    th = threading.Thread(target=arbeit)
    th.start()
    ende = time.time() + 20
    while lauf._proc is None and time.time() < ende:
        time.sleep(0.05)
    pid = lauf._proc.pid
    assert stimmen.aktiver_lauf() is lauf
    with pytest.raises(stimmen.GpuBelegt):              # ein zweiter Lauf im selben Programm wird abgewiesen
        stimmen.umwandeln(projekt, "probe_funk_01", s["ref"], lauf=stimmen.Lauf(max_warten_s=0))
    t0 = time.time()
    lauf.abbrechen()
    th.join(15)
    assert time.time() - t0 < 12 and isinstance(fehler[0], stimmen.Abgebrochen)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert ton.lade(projekt, "probe_funk_01")["versionen"] == [1] and not werkzeuge["sperre"].exists()
    assert stimmen.aktiver_lauf() is None
    monkeypatch.delenv("AU2_STUB_SCHLAF")
    monkeypatch.setenv("AU2_STUB_FEHLER", "1")
    with pytest.raises(RuntimeError, match="out of memory"):
        stimmen.umwandeln(projekt, "probe_funk_01", s["ref"])
    assert not werkzeuge["sperre"].exists()


# ---------------------------------------------------------------------------------------------- Synthetisch + TTS
def test_synthetische_stimme_und_sprechen(projekt, tmp_path, werkzeuge):
    from core.dienste import stimmen, ton
    s = stimmen.stimme_synthetisch(projekt, "Hafenarbeiter alt", "rauer älterer Hafenarbeiter, tiefe Stimme", seed=7)
    assert s["art"] == "synthetisch" and s["kennzeichen"] == "synthetisch" and s["verwendbar"]
    assert s["herkunft"]["lizenz"] == "Apache-2.0" and s["herkunft"]["seed"] == 7 and 5 <= s["referenz_laenge_s"] <= 30
    q = [x for x in _log(werkzeuge) if x["werkzeug"] == "qwen"][-1]
    assert q["skript"] == "qwen_sprechen.py" and q["sperre"] and q["job"]["auftraege"][0]["instruct"].startswith("rauer")
    assert q["job"]["auftraege"][0]["sprache"] == "German"
    ton.zeilen_setzen(projekt, [{"line_id": "hafen.ruf.01", "rolle": "Hafenarbeiter", "text": "Vorsicht, Last!"}])
    erg = stimmen.sprechen(projekt, s["ref"], line_id="hafen.ruf.01")
    man = erg["manifest"]
    assert man["quelle"] == "tts" and man["tts"]["angeglichen"] and man["tts"]["text"] == "Vorsicht, Last!"
    assert man["stimme_herkunft"]["kennzeichen"] == "synthetisch" and man["rolle"] == "Hafenarbeiter"
    p = {x["punkt"]: x["ok"] for x in man["pruefung"]}
    assert p["freigabe"] is True and p["zielstimme"] is True
    assert ton.zeilen(projekt)[0]["ton"] == erg["ton"]
    assert [x["werkzeug"] for x in _log(werkzeuge)][-2:] == ["qwen", "seedvc"]   # angleichen per Seed-VC
    # zweite Fassung derselben Zeile → v2; ohne Angleichen nur Qwen
    erg2 = stimmen.sprechen(projekt, s["ref"], line_id="hafen.ruf.01", angleichen=False)
    assert erg2["version"] == 2 and not erg2["manifest"]["tts"]["angeglichen"]
    # Lieferung ohne Personen-Freigabe möglich (synthetisch)
    assert ton.abnehmen(projekt, erg["ton"], 2)["lieferung"]
    # Personenstimmen sprechen nicht per TTS
    pers = _personenstimme(projekt, tmp_path)
    with pytest.raises(stimmen.NichtErlaubt, match="synthetisch"):
        stimmen.sprechen(projekt, pers["ref"], text="Hallo")


def test_entrauschen_deep_filter(projekt, tmp_path, werkzeuge, monkeypatch):
    from core.dienste import ton
    roh = _sinus(tmp_path / "roh.wav", 1.5, 200)
    z = {"line_id": "a.01", "rolle": "R", "text": "Test"}
    erg = ton.aufnahme_speichern(projekt, roh, z, entrauschen=True)
    assert "DeepFilterNet" in erg["manifest"]["automatik"]
    erg = ton.aufnahme_speichern(projekt, roh, z, tid=erg["ton"], entrauschen=False)
    assert "afftdn" in erg["manifest"]["automatik"]
    monkeypatch.setenv("KNETOMATI_DEEPFILTER", str(tmp_path / "gibtsnicht"))
    erg = ton.aufnahme_speichern(projekt, roh, z, tid=erg["ton"], entrauschen=True)
    assert "afftdn" in erg["manifest"]["automatik"] and "deep-filter nicht genutzt" in erg["manifest"]["automatik"]


# ---------------------------------------------------------------------------------------------- MCP
def test_mcp_stimmen(projekt, tmp_path, werkzeuge):
    import mcp_server
    from core.dienste import stimmen

    def ruf(werkzeug, **a):
        r = mcp_server.call_tool(werkzeug, {"projekt": projekt, **a})
        return r, (json.loads(r["content"][0]["text"]) if not r.get("isError") else r["content"][0]["text"])
    namen = {t["name"] for t in mcp_server.tools()}
    assert {"ton_stimmen", "ton_stimme_erfinden", "ton_umwandeln", "ton_sprechen"} <= namen
    _r, d = ruf("ton_stimmen")
    assert d["stimmen"] == [] and d["werkzeuge"]["seedvc"]["ok"] and d["gpu"] == "frei"
    _r, d = ruf("ton_stimme_erfinden", name="Robo", beschreibung="metallische Roboterstimme, monoton")
    assert d["stimme"]["kennzeichen"] == "synthetisch"
    _aufnahme(projekt, tmp_path)
    # Personenstimme ohne Einwilligung (z. B. von Hand abgelegt) wird verweigert
    sd = stimmen._wurzel(projekt, "projekt") / "heimlich"
    sd.mkdir(parents=True)
    _sinus(sd / "referenz.wav", 6.0)
    (sd / "stimme.json").write_text(json.dumps({"id": "heimlich", "name": "Heimlich", "art": "person",
                                                "referenz": "referenz.wav"}))
    _r, d = ruf("ton_stimmen")
    heim = next(x for x in d["stimmen"] if x["id"] == "heimlich")
    assert heim["verwendbar"] is False and "Einwilligung" in heim["grund"]
    r, t = ruf("ton_umwandeln", ton="probe_funk_01", stimme="heimlich")
    assert r.get("isError") and "Einwilligung" in t
    _r, d = ruf("ton_umwandeln", ton="ton:probe_funk_01", stimme="robo", diffusion_steps=8)
    assert d["version"] == 2 and d["basis"] == 1 and d["umwandlung"]["parameter"]["diffusion_steps"] == 8
    _r, d = ruf("ton_sprechen", stimme="robo", text="Systeme bereit.")
    assert d["version"] == 1 and d["tts"]["werkzeug"].startswith("Qwen3-TTS")
    werkzeuge["sperre"].write_text('{"wer": "anderer"}')
    r, t = ruf("ton_sprechen", stimme="robo", text="Noch einmal.", warten_s=0)
    assert r.get("isError") and "GPU" in t and "anderer" in t


# ---------------------------------------------------------------------------------------------- Oberfläche
def test_stimmen_seite_und_umwandeln_im_detail(fenster, tmp_path, werkzeuge):
    from core.dienste import projekte, stimmen, ton
    f = fenster
    pid = projekte.anlegen("Stimmwelt", "godot")["id"]
    _aufnahme(pid, tmp_path)
    s = _personenstimme(pid, tmp_path)
    stimmen.stimme_synthetisch(pid, "Robo", "metallische Roboterstimme")
    f._projekte_laden()
    f.kontext.setze_projekt(pid)
    f.welt_setzen("ton")
    f.zeige("ton_stimmen")
    seite = f.seiten["ton_stimmen"]
    seite.neu()
    assert f.welt == "ton" and seite.spalte.count() == 2 and seite.b_synth.isEnabled()
    f.ton_oeffnen("probe_funk_01")
    det = f.seiten["ton_detail"]
    assert det.k_umw.isVisibleTo(det)
    det.stimm_wahl.setCurrentIndex(det.stimm_wahl.findData(s["ref"]))
    assert det.b_umw.isEnabled() and not det.b_tts.isEnabled()        # Personenstimme: umwandeln ja, sprechen nein
    det.umw_regler.setze("diffusion_steps", 6)
    det.umw_regler.setze("tonhoehe_hs", 2)
    det.umwandeln()
    assert warte(lambda: det.version == 2, 30), det.l_umw_fehlt.text()
    assert det._vorversion() == 1 and det.ab.knoepfe[1].isEnabled()
    man = ton.manifest_lesen(ton.version_pfad(pid, "probe_funk_01", 2))
    assert man["umwandlung"]["parameter"]["diffusion_steps"] == 6 and man["umwandlung"]["parameter"]["tonhoehe_hs"] == 2
    # Aufnahme-Seite: Zielstimme wählen, 🤖 spricht eine neue Zeile
    ton.zeile_hinzu(pid, "Systeme bereit", "Roboter", "robo.01")
    f.zeige("ton_aufnahme")
    auf = f.seiten["ton_aufnahme"]
    auf.neu()
    auf.stimm_wahl.setCurrentIndex(auf.stimm_wahl.findData("robo"))
    i = next(k for k, c in enumerate(auf._karten) if c.z["line_id"] == "robo.01")
    assert auf._karten[i].b_tts.isEnabled() and not auf._karten[i].b_umw.isEnabled()
    auf.sprechen(i)
    assert warte(lambda: any(z.get("ton") for z in ton.zeilen(pid) if z["line_id"] == "robo.01"), 30)
    assert warte(lambda: not stimmen.aktiver_lauf(), 10)
    tid = next(z["ton"] for z in ton.zeilen(pid) if z["line_id"] == "robo.01")
    assert ton.lade(pid, tid)["manifest"]["quelle"] == "tts"


def test_stimmen_seite_ohne_werkzeuge(fenster):
    from core.dienste import projekte
    f = fenster
    pid = projekte.anlegen("Ohnewerk", "godot")["id"]
    f._projekte_laden()
    f.kontext.setze_projekt(pid)
    f.zeige("ton_stimmen")
    seite = f.seiten["ton_stimmen"]
    assert not seite.b_synth.isEnabled()
    texte = [seite.wk.layout().itemAt(i).widget().text() for i in range(seite.wk.layout().count())]
    assert any("Seed-VC fehlt" in t for t in texte)


# ---------------------------------------------------------------------------------------------- Repo
def test_keine_stimmen_oder_pfade_im_repo():
    neu = [PROG / "core" / "dienste" / "stimmen.py", PROG / "app" / "ui" / "ton" / "stimmen.py",
           PROG / "werkzeuge" / "stimmen" / "qwen_sprechen.py"]
    for p in neu:
        t = p.read_text(encoding="utf-8")
        assert "/home/" not in t and "/media/" not in t, p
        assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", t), p           # keine E-Mail-Adressen
    tonfiles = [p for p in PROG.rglob("*") if p.suffix.lower() in (".wav", ".flac", ".ogg", ".mp3")
                and ".venv" not in p.parts and "node_modules" not in p.parts]
    assert tonfiles == []
