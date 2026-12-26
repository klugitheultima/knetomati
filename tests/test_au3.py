"""AU3: Geräusche erzeugen (Stable Audio 3 Small SFX über ComfyUI), Varianten, Ton an 3D-Clips (beilagen/ton.json),
Stapel-Sprechen (Qwen lädt einmal) und Zeilen de/en mit gleicher line_id.

ComfyUI ist durch eine kleine Attrappe ersetzt (HTTP-Server mit /prompt, /history, /queue, /view, /interrupt, /free).
Sie läuft als **echter Unterprozess** – entweder vorher gestartet („ComfyUI läuft schon“) oder von
``core.motoren.comfyui.ComfyUI.starten`` über die venv-Startdatei der Test-Werkstatt (derselbe Weg wie beim Kneten).
Sie erzeugt Sinustöne mit fester Spitze (−4 dBFS) als FLAC. Port und GPU-Sperre zeigen in den Testordner, nie auf
8188 bzw. /tmp/knetomati_gpu.lock."""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.test_au2 import _log, _python_starter, werkzeuge  # noqa: F401
from tests.test_gui import fenster, warte, ws  # noqa: F401

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")

PROG = Path(__file__).resolve().parent.parent

# Attrappe ComfyUI: „main.py --listen H --port P … --output-directory O“. Ein Arbeiter rechnet die Graphen nacheinander
# (wie ComfyUI): Sinus mit Spitze −4 dBFS, Frequenz aus dem Seed, Dauer aus EmptyLatentAudio. Protokoll je Graph.
COMFY_STUB = r'''
import json, os, sys, threading, time, subprocess, urllib.parse, uuid, tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
a = sys.argv[1:]
if a and a[0].endswith("main.py"):
    a = a[1:]
arg = {}
i = 0
while i < len(a):
    if a[i].startswith("--") and i + 1 < len(a) and not a[i + 1].startswith("--"):
        arg[a[i]] = a[i + 1]; i += 2
    else:
        arg[a[i]] = True; i += 1
PORT = int(arg.get("--port", 8188))
AUS = arg.get("--output-directory") or tempfile.mkdtemp(prefix="stub_comfy_")
LOG = os.environ.get("AU3_STUB_LOG")
SCHLAF = float(os.environ.get("AU3_STUB_SCHLAF") or 0)
SPERRE = os.environ.get("KNETOMATI_GPU_SPERRE", "")
lock = threading.Lock()
pending, running, history, interrupt = [], [], {}, threading.Event()

def log(**k):
    if LOG:
        with open(LOG, "a") as f:
            f.write(json.dumps(k) + "\n")

def arbeiter():
    while True:
        with lock:
            job = pending.pop(0) if pending else None
            if job:
                running.append(job)
        if not job:
            time.sleep(0.05); continue
        pid, g = job
        interrupt.clear()
        t0 = time.time()
        while time.time() - t0 < SCHLAF and not interrupt.is_set():
            time.sleep(0.05)
        ks = next(v for v in g.values() if v["class_type"] == "KSampler")
        pos = g[str(ks["inputs"]["positive"][0])]["inputs"]["text"]
        sek = next(v for v in g.values() if v["class_type"] == "EmptyLatentAudio")["inputs"]["seconds"]
        pref = next(v for v in g.values() if v["class_type"].startswith("SaveAudio"))["inputs"]["filename_prefix"]
        log(art="graph", prompt=pos, seed=ks["inputs"]["seed"], steps=ks["inputs"]["steps"], sekunden=sek,
            sperre=os.path.exists(SPERRE), unterbrochen=interrupt.is_set())
        if interrupt.is_set():
            ein = {"status": {"status_str": "error", "completed": False,
                              "messages": [["execution_interrupted", {"exception_message": "Interrupted"}]]}, "outputs": {}}
        else:
            sub, name = os.path.split(pref)
            os.makedirs(os.path.join(AUS, sub), exist_ok=True)
            datei = name + "_00001_.flac"
            f = 200 + (int(ks["inputs"]["seed"]) % 50) * 10
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                            f"sine=f={f}:d={sek}:sample_rate=44100", "-af", "volume=14.06dB,pan=stereo|c0=c0|c1=c0",
                            os.path.join(AUS, sub, datei)], check=True)
            ein = {"status": {"status_str": "success", "completed": True, "messages": []},
                   "outputs": {"8": {"audio": [{"filename": datei, "subfolder": sub, "type": "output"}]}}}
        with lock:
            running.clear()
            history[pid] = ein

class H(BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass
    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/system_stats":
            return self._json({"system": {"stub": True}})
        if u.path.startswith("/history/"):
            pid = u.path.rsplit("/", 1)[1]
            with lock:
                return self._json({pid: history[pid]} if pid in history else {})
        if u.path == "/queue":
            with lock:
                return self._json({"queue_running": [[0, p] for p, _ in running],
                                   "queue_pending": [[1, p] for p, _ in pending]})
        if u.path == "/view":
            q = urllib.parse.parse_qs(u.query)
            p = os.path.join(AUS, q.get("subfolder", [""])[0], q["filename"][0])
            log(art="view", datei=q["filename"][0])
            b = open(p, "rb").read()
            self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers()
            return self.wfile.write(b)
        self._json({}, 404)
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/prompt":
            pid = uuid.uuid4().hex
            with lock:
                pending.append((pid, body["prompt"]))
            return self._json({"prompt_id": pid, "number": 1})
        if self.path == "/queue":
            with lock:
                weg = set(body.get("delete") or [])
                pending[:] = [x for x in pending if x[0] not in weg]
            log(art="queue_delete", ids=list(weg))
            return self._json({})
        if self.path == "/interrupt":
            log(art="interrupt"); interrupt.set(); return self._json({})
        if self.path == "/free":
            log(art="free"); return self._json({})
        self._json({}, 404)

threading.Thread(target=arbeiter, daemon=True).start()
log(art="start", port=PORT, aus=AUS)
ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
'''


def _freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _lauscht(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False


@pytest.fixture
def comfy(tmp_path, monkeypatch, werkstatt_tmp):
    """Test-Werkstatt mit ComfyUI-Attrappe (venv-Startdatei + main.py) und den beiden Modelldateien (leer)."""
    from core.dienste import geraeusche
    w = werkstatt_tmp
    cdir = w / "comfyui"
    (cdir / "models" / "checkpoints").mkdir(parents=True)
    (cdir / "models" / "text_encoders").mkdir(parents=True)
    (cdir / "models" / "checkpoints" / geraeusche.MODELL_DATEI).write_bytes(b"attrappe")
    (cdir / "models" / "text_encoders" / geraeusche.TEXTENCODER_DATEI).write_bytes(b"attrappe")
    (cdir / "main.py").write_text(COMFY_STUB)
    (cdir / "extra_model_paths.yaml").write_text("# Attrappe\n")
    _python_starter(cdir / ".venv" / "bin" / "python", cdir / "main.py")
    port = _freier_port()
    monkeypatch.setenv("KNETOMATI_COMFY_PORT", str(port))
    monkeypatch.setenv("KNETOMATI_GPU_SPERRE", str(tmp_path / "gpu.lock"))
    monkeypatch.setenv("AU3_STUB_LOG", str(tmp_path / "comfy.log"))
    monkeypatch.setattr(geraeusche, "_gpu_fremde", lambda: [])
    procs = []

    def starte_selbst():
        p = subprocess.Popen([sys.executable, str(cdir / "main.py"), "--port", str(port)], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        procs.append(p)
        ende = time.time() + 15
        while time.time() < ende and not _lauscht(port):
            time.sleep(0.1)
        return p
    info = {"dir": w, "port": port, "log": tmp_path / "comfy.log", "sperre": tmp_path / "gpu.lock",
            "starte_selbst": starte_selbst}
    yield info
    for p in procs:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(timeout=10)


def _clog(c) -> list[dict]:
    p = c["log"]
    return [json.loads(z) for z in p.read_text().splitlines()] if p.is_file() else []


@pytest.fixture
def projekt():
    from core.dienste import projekte
    return projekte.anlegen("Geraeuschprobe", "godot")["id"]


# ---------------------------------------------------------------------------------------------- Kern
def test_prompt_vorschlag_und_graph(werkstatt_tmp):
    from core.dienste import geraeusche
    p = geraeusche.prompt_vorschlag("Rostige Stahltür öffnet langsam, Knarzen, kurzer Hall, 2 Sekunden")
    assert p == "rusty steel door opening slow, creak, short reverb"
    assert geraeusche.prompt_vorschlag("Unbekanntwort Motor") == "Unbekanntwort engine"
    g = geraeusche.graph_bauen("metal clang", 2.5, 11, 8, "audio/x")
    assert geraeusche.workflow()[1] == "eingebaut"
    ks = next(v for v in g.values() if v["class_type"] == "KSampler")
    assert ks["inputs"]["seed"] == 11 and g[ks["inputs"]["positive"][0]]["inputs"]["text"] == "metal clang"
    assert g[ks["inputs"]["negative"][0]]["inputs"]["text"] == ""
    # Workflow aus der Werkstatt (andere Knotennummern, _meta) wird über die Knotentypen gefüllt
    neu = {k: str(int(k) + 10) for k in geraeusche._eingebauter_graph()}
    wf = {}
    for k, v in geraeusche._eingebauter_graph().items():
        v = json.loads(json.dumps(v))
        v["inputs"] = {n: ([neu[x[0]], x[1]] if isinstance(x, list) else x) for n, x in v["inputs"].items()}
        wf[neu[k]] = {**v, "_meta": {"title": "PLATZHALTER"}}
    ziel = werkstatt_tmp / geraeusche.WORKFLOW_REL
    ziel.parent.mkdir(parents=True)
    ziel.write_text(json.dumps(wf))
    g2 = geraeusche.graph_bauen("door slam", 3.0, 5)
    assert geraeusche.workflow()[1].startswith("werkstatt:")
    ks2 = next(v for v in g2.values() if v["class_type"] == "KSampler")
    assert g2[ks2["inputs"]["positive"][0]]["inputs"]["text"] == "door slam" and ks2["inputs"]["seed"] == 5


def test_status_ohne_modelle(werkstatt_tmp):
    from core.dienste import geraeusche
    st = geraeusche.status()
    assert not st["ok"] and "ComfyUI" in st["text"]
    (werkstatt_tmp / "comfyui" / ".venv" / "bin").mkdir(parents=True)
    (werkstatt_tmp / "comfyui" / ".venv" / "bin" / "python").write_text("")
    st = geraeusche.status()
    assert not st["ok"] and "Stable Audio" in st["text"] and "T5Gemma" in st["text"]


def test_erzeugen_startet_comfy_wie_beim_kneten(projekt, comfy):
    """ComfyUI läuft nicht → Start über ComfyUI.starten (venv der Werkstatt), 3 Varianten, Sperre, danach beendet."""
    from core.dienste import geraeusche, ton
    assert not _lauscht(comfy["port"])
    t = geraeusche.vorbereiten(projekt, "rostige Stahltür, Knarzen", None, name="Stahltür", gruppe="tueren",
                               aktion="oeffnen")
    assert t["status"] == "text" and t["art"] == "sfx" and t["klasse"] == "sfx_kurz"
    erg = geraeusche.erzeugen(projekt, t["id"], "rusty steel door, creak", 2.0, 3, 5, beschreibung="rostige Stahltür")
    assert erg["varianten"] == [1, 2, 3] and erg["versionen"] == [1, 2, 3]
    graphen = [e for e in _clog(comfy) if e["art"] == "graph"]
    assert [g["seed"] for g in graphen] == [5, 6, 7] and all(g["sperre"] for g in graphen)
    assert all(g["prompt"] == "rusty steel door, creak" and g["sekunden"] == 2.0 and g["steps"] == 8 for g in graphen)
    assert not comfy["sperre"].exists()                                    # eigene Sperre wieder weg
    assert warte_bis(lambda: not _lauscht(comfy["port"]), 15)              # selbst gestartet → wieder beendet
    assert (comfy["dir"] / "logs" / "comfyui.log").is_file()               # gleicher Weg wie beim Kneten
    for n, nr in zip(erg["versionen"], (1, 2, 3)):
        man = ton.manifest_lesen(ton.version_pfad(projekt, t["id"], n))
        assert man["variante"] == nr and man["quelle"] == "stable_audio_3_small_sfx"
        assert man["erzeugung"]["herkunft"] == "stable_audio_3_small_sfx" and man["erzeugung"]["seed"] == 4 + nr
        assert man["lizenz"]["art"] == "Stability AI Community License" and "Gemma" in man["lizenz"]["textencoder"]
        m = man["messung"]
        assert abs(m["spitze_dbfs"] - (-4.0)) < 0.3 and m["kanaele"] == 2 and 1.9 < m["laenge_s"] < 2.1
        pk = {p["punkt"]: p for p in man["pruefung"]}
        assert pk["spitze"]["ok"] and pk["true_peak"]["ok"] and "lautheit" not in pk   # sfx_kurz: kein LUFS-Ziel
    # Lieferpfad: {nr} je Variante; ohne {nr} in der Vorlage hängt Variante ≥ 2 eine Nummer an
    t = ton.lade(projekt, t["id"])
    pfade = [ton.lieferpfad(projekt, ton.manifest_lesen(ton.version_pfad(projekt, t["id"], n)), "ogg", t) for n in (1, 2, 3)]
    assert pfade == [f"ton/sfx/{t['id']}.ogg", f"ton/sfx/{t['id']}_02.ogg", f"ton/sfx/{t['id']}_03.ogg"]
    assert ton.liste(projekt)[0]["varianten"] == 3


def warte_bis(f, sek):
    ende = time.time() + sek
    while time.time() < ende:
        if f():
            return True
        time.sleep(0.1)
    return False


def test_comfy_laeuft_schon_warteschlange_nutzen(projekt, comfy):
    """Läuft ComfyUI schon, geht der Graph in deren Warteschlange; die Instanz bleibt danach an (nicht unsere)."""
    from core.dienste import geraeusche, ton
    p = comfy["starte_selbst"]()
    t = geraeusche.vorbereiten(projekt, "Glas zerbricht", None)
    erg = geraeusche.erzeugen(projekt, t["id"], "glass shatter", 1.0, 1, 3)
    assert erg["versionen"] == [1] and p.poll() is None and _lauscht(comfy["port"])
    assert any(e["art"] == "view" for e in _clog(comfy))                    # Datei über /view abgeholt
    man = ton.manifest_lesen(ton.version_pfad(projekt, t["id"]))
    assert man["erzeugung"]["comfyui"] == "laufende Instanz"
    assert not comfy["sperre"].exists()


def test_fremde_sperre_warten_und_fehler(projekt, comfy):
    from core.dienste import geraeusche, stimmen
    comfy["sperre"].write_text(json.dumps({"wer": "jemand anderes", "seit": "jetzt", "pid": 1}))
    t = geraeusche.vorbereiten(projekt, "Schuss", None)
    with pytest.raises(stimmen.GpuBelegt, match="jemand anderes"):
        geraeusche.erzeugen(projekt, t["id"], "gunshot", 1.0, 1, 1, lauf=stimmen.Lauf(max_warten_s=0.3))
    assert json.loads(comfy["sperre"].read_text())["wer"] == "jemand anderes"   # fremde Sperre bleibt
    assert not [e for e in _clog(comfy) if e["art"] == "graph"]


def test_varianten_anlegen_neu_erzeugen_und_bearbeiten(projekt, comfy, tmp_path):
    from core.dienste import geraeusche, ton
    comfy["starte_selbst"]()
    t = geraeusche.vorbereiten(projekt, "Schritte auf Kies", None)
    geraeusche.erzeugen(projekt, t["id"], "footsteps on gravel", 1.0, 2, 100)
    erg = geraeusche.variante_anlegen(projekt, t["id"], seed=500)
    assert erg["varianten"] == [3] and geraeusche.varianten(projekt, t["id"]) == {1: [1], 2: [2], 3: [3]}
    # Variante 2 neu erzeugen: neue Version, Basis = alte Version von Variante 2
    erg = geraeusche.erzeugen(projekt, t["id"], "footsteps on gravel, slower", 1.0, 1, 7, varianten_nr=[2], basis=2)
    man = ton.manifest_lesen(ton.version_pfad(projekt, t["id"], erg["versionen"][0]))
    assert man["variante"] == 2 and man["basis"] == 2 and man["erzeugung"]["prompt"].endswith("slower")
    # Regler auf eine erzeugte Version: Variante, Erzeugung und Lizenz bleiben
    b = ton.bearbeiten(projekt, t["id"], {"lautstaerke_db": -2}, basis=erg["versionen"][0])
    bm = b["manifest"]
    assert bm["variante"] == 2 and bm["erzeugung"]["seed"] == 7 and bm["lizenz"]["art"].startswith("Stability")
    # Variante aus einer Datei
    from tests.test_au2 import _sinus
    v = geraeusche.variante_aus_datei(projekt, t["id"], _sinus(tmp_path / "eigen.wav", 0.5, 300))
    assert v["manifest"]["variante"] == 4 and v["manifest"]["lizenz"] == {"art": "eigen"}
    assert geraeusche.letzte_erzeugung(projekt, t["id"])["prompt"].endswith("slower")


def _warteschlange(comfy):
    from core.motoren.comfyui import ComfyUI
    from core.motoren.warteschlange import Warteschlange
    return Warteschlange(comfy["dir"], comfy=ComfyUI(comfy["dir"], port=comfy["port"]))


def _warte_job(w, jid, sek=60):
    ende = time.time() + sek
    while time.time() < ende:
        j = next(x for x in w.liste() if x["id"] == jid)
        if j["status"] in ("fertig", "fehler", "abgebrochen"):
            return j
        time.sleep(0.1)
    raise AssertionError("Job nicht fertig")


def test_warteschlange_job_ton_mit_auftrag(projekt, comfy):
    """In der App: Job-Art „ton“ in der Warteschlange, mit deren ComfyUI-Instanz (startet und beendet sie)."""
    from core.dienste import auftraege, geraeusche, ton
    a = ton.auftrag_anlegen(projekt, "Kran Motor", "sfx", "Kran fährt an")
    tid = ton.ton_id(a["modell"])
    t = geraeusche.vorbereiten(projekt, "Kran fährt an", None, tid=tid)
    w = _warteschlange(comfy)
    try:
        jid = w.einreihen("ton", geraeusche.job_daten(projekt, t["id"], "crane engine starting", dauer_s=1.0,
                                                      varianten=2, seed=9, auftrag=a["id"]))
        j = _warte_job(w, jid)
        assert j["status"] == "fertig", j
        assert j["ergebnis"]["varianten"] == [1, 2]
        assert auftraege.lade(projekt, a["id"])["status"] == "abnahme"
        assert warte_bis(lambda: not _lauscht(comfy["port"]) and w.comfy.pid is None, 20)
        assert any(e["art"] == "free" for e in _clog(comfy))
    finally:
        w.beenden()


def test_warteschlange_abbrechen_nur_eigener_graph(projekt, comfy, monkeypatch):
    from core.dienste import geraeusche
    monkeypatch.setenv("AU3_STUB_SCHLAF", "20")
    t = geraeusche.vorbereiten(projekt, "Sirene", None)
    w = _warteschlange(comfy)
    try:
        jid = w.einreihen("ton", geraeusche.job_daten(projekt, t["id"], "siren", dauer_s=1.0, varianten=1, seed=1))
        assert warte_bis(lambda: any(e["art"] == "start" for e in _clog(comfy)), 20)
        assert warte_bis(lambda: "Variante" in next(x for x in w.liste() if x["id"] == jid)["meldung"], 20)
        w.abbrechen(jid)
        j = _warte_job(w, jid, 30)
        assert j["status"] == "abgebrochen"
        assert any(e["art"] in ("interrupt", "queue_delete") for e in _clog(comfy))
        assert not comfy["sperre"].exists()
    finally:
        w.beenden()


def test_warteschlange_fehler_klartext(projekt, comfy, monkeypatch):
    from core.dienste import geraeusche
    t = geraeusche.vorbereiten(projekt, "Tür", None)
    (comfy["dir"] / "comfyui" / "models" / "checkpoints" / geraeusche.MODELL_DATEI).unlink()
    w = _warteschlange(comfy)
    try:
        j = _warte_job(w, w.einreihen("ton", geraeusche.job_daten(projekt, t["id"], "door")))
        assert j["status"] == "fehler" and "Stable Audio 3 Small SFX" in j["meldung"]
    finally:
        w.beenden()


# ---------------------------------------------------------------------------------------------- MCP + Clip
def glb_mit_clip(pfad: Path, clip="Oeffnen", dauer=2.0, knoten="Tuer"):
    """Kleines GLB: ein Knoten mit einer Animation (Rotation, 2 Schlüssel)."""
    zeiten = struct.pack("<2f", 0.0, dauer)
    rot = struct.pack("<8f", 0, 0, 0, 1, 0, 0.7071, 0, 0.7071)
    bin_ = zeiten + rot
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
         "nodes": [{"name": "Wurzel", "children": [1]}, {"name": knoten}],
         "buffers": [{"byteLength": len(bin_)}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 8}, {"buffer": 0, "byteOffset": 8, "byteLength": 32}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": 2, "type": "SCALAR", "min": [0.0], "max": [dauer]},
                       {"bufferView": 1, "componentType": 5126, "count": 2, "type": "VEC4"}],
         "animations": [{"name": clip, "samplers": [{"input": 0, "output": 1}],
                         "channels": [{"sampler": 0, "target": {"node": 1, "path": "rotation"}}]}]}
    js = json.dumps(j).encode()
    js += b" " * (-len(js) % 4)
    inhalt = struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(bin_), 0x004E4942) + bin_
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + len(inhalt)) + inhalt)


def test_mcp_ton_erzeugen_und_an_clip(projekt, comfy):
    from core.dienste import auftraege, projekte, ton, ton_mcp
    comfy["starte_selbst"]()
    r = ton_mcp.aufruf("ton_erzeugen", {"projekt": projekt, "beschreibung": "schwere Stahltür öffnet",
                                         "prompt": "heavy steel door opening", "dauer_s": 1.0, "varianten": 2,
                                         "seed": 3, "gruppe": "tueren", "aktion": "oeffnen"})
    erg = json.loads(r["content"][0]["text"])
    assert erg["varianten"] == [1, 2] and erg["schluessel"].startswith("ton:")
    tid = erg["ton"]
    # Ton-Auftrag: Beschreibung kommt aus dem Auftrag, Status → abnahme
    a = ton.auftrag_anlegen(projekt, "Hupe", "sfx", "kurze Hupe")
    r2 = json.loads(ton_mcp.aufruf("ton_erzeugen", {"projekt": projekt, "auftrag": a["id"], "prompt": "short horn",
                                                    "varianten": 1, "dauer_s": 1.0})["content"][0]["text"])
    assert r2["ton"] == ton.ton_id(a["modell"]) and auftraege.lade(projekt, a["id"])["status"] == "abnahme"
    # leerer Prompt und keine Beschreibung → Klartext
    with pytest.raises(ValueError):
        ton_mcp.aufruf("ton_erzeugen", {"projekt": projekt})
    # Ton an den Clip eines 3D-Modells
    b = projekte.bereich_anlegen(projekt, "Tore")
    m = projekte.modell_anlegen(projekt, b, "Werkstor")
    n, vd = projekte.neue_version(projekt, b, m)
    glb_mit_clip(vd / "modell.glb")
    (vd / "manifest.json").write_text(json.dumps({"modell": m, "version": n, "status": "abnahme"}))
    r = json.loads(ton_mcp.aufruf("ton_an_clip", {"projekt": projekt, "bereich": b, "modell": m, "ton": tid,
                                                  "clip": "Oeffnen", "zeit_s": 0.2, "knoten": "Wurzel/Tuer"})
                   ["content"][0]["text"])
    assert r["geschrieben"] and not r["fehler"] and not r["warnungen"], r
    beil = json.loads((vd / "beilagen" / "ton.json").read_text())
    e = beil["ereignisse"][0]
    assert beil["format"] == 1 and e["clip"] == "Oeffnen" and e["art"] == "einmal" and e["knoten"] == "Wurzel/Tuer"
    assert e["dateien"] == [f"ton/sfx/{tid}.ogg", f"ton/sfx/{tid}_02.ogg"] and not ton.beilage_pruefen(beil)
    assert ton.lade(projekt, tid)["bezug"]["clip"] == "Oeffnen"
    # gleiche id ersetzt; Schleife bekommt loop_id; falscher Clip → Warnung; nur_pruefen schreibt nicht
    r = ton.ton_id(tid)
    from core.dienste import ton_clip
    erg = ton_clip.ton_an_clip(projekt, b, m, ton=r, zustand="laeuft", art="start", id="motor_lauf")
    assert erg["geschrieben"] and erg["daten"]["ereignisse"][-1]["loop_id"]
    erg = ton_clip.ton_an_clip(projekt, b, m, ton=r, clip="Schliessen", zeit_s=5, nur_pruefen=True)
    assert not erg["geschrieben"] and any("Schliessen" in w for w in erg["warnungen"])
    assert len(json.loads((vd / "beilagen" / "ton.json").read_text())["ereignisse"]) == 2
    erg = ton_clip.ton_an_clip(projekt, b, m, ereignisse=[{"id": "kaputt", "clip": "Oeffnen", "zeit_s": 0, "art": "laut",
                                                          "dateien": ["/abs.ogg"]}])
    assert erg["fehler"] and not erg["geschrieben"]
    erg = ton_clip.ton_an_clip(projekt, b, m, entfernen=["motor_lauf"])
    assert erg["geschrieben"] and [x["id"] for x in erg["daten"]["ereignisse"]] == [e["id"]]


# ---------------------------------------------------------------------------------------------- Stapel + de/en
def test_zeilen_de_en_gleiche_line_id(projekt, tmp_path):
    from core.dienste import ton
    from tests.test_au2 import _sinus
    ton.zeilen_setzen(projekt, [{"line_id": "probe.01", "rolle": "Funker", "text": "Zug kommt", "sprache": "de"},
                                {"line_id": "probe.01", "rolle": "Funker", "text": "Train coming", "sprache": "en"},
                                {"line_id": "probe.01", "rolle": "Funker", "text": "doppelt", "sprache": "de"}])
    zs = ton.zeilen(projekt)
    assert [(z["line_id"], z["sprache"]) for z in zs] == [("probe.01", "de"), ("probe.01", "en"), ("probe.01_2", "de")]
    erg = ton.aufnahme_speichern(projekt, _sinus(tmp_path / "en.wav", 1.0), zs[1])
    assert erg["ton"] == "probe_01_en"
    zs = ton.zeilen(projekt)
    assert zs[1].get("ton") == "probe_01_en" and not zs[0].get("ton")


def test_stapel_alle_zeilen_einer_figur(projekt, werkzeuge):
    from core.dienste import stimmen, ton
    stimmen.stimme_synthetisch(projekt, "Robo", "metallische Roboterstimme")
    ton.zeilen_setzen(projekt, [{"line_id": "robo.01", "rolle": "Roboter", "text": "Systeme bereit"},
                                {"line_id": "robo.01", "rolle": "Roboter", "text": "Systems ready", "sprache": "en"},
                                {"line_id": "robo.02", "rolle": "Roboter", "text": "Ladung erkannt"},
                                {"line_id": "funk.01", "rolle": "Funker", "text": "Zug kommt"}])
    vorher = len([x for x in _log(werkzeuge) if x["werkzeug"] == "qwen"])
    erg = stimmen.sprechen_stapel(projekt, "robo", rolle="Roboter")
    qwen = [x for x in _log(werkzeuge) if x["werkzeug"] == "qwen"][vorher:]
    assert len(qwen) == 1 and len(qwen[0]["job"]["auftraege"]) == 3 and qwen[0]["sperre"]   # Modell nur einmal geladen
    assert [x["sprache"] for x in qwen[0]["job"]["auftraege"]] == ["German", "English", "German"]
    assert len(erg["gesprochen"]) == 3 and not erg["fehler"] and erg["angeglichen"]
    zs = {(z["line_id"], z["sprache"]): z for z in ton.zeilen(projekt)}
    assert zs[("robo.01", "de")]["ton"] == "robo_01" and zs[("robo.01", "en")]["ton"] == "robo_01_en"
    assert not zs[("funk.01", "de")].get("ton")
    man = ton.lade(projekt, "robo_01_en")["manifest"]
    assert man["quelle"] == "tts" and man["tts"]["stapel"] == 3 and man["sprache"] == "en"
    assert not werkzeuge["sperre"].exists()
    # nur_ohne_ton: nichts mehr offen → freundlicher Fehler; per MCP mit Rolle
    with pytest.raises(ValueError, match="Keine passenden Zeilen"):
        stimmen.sprechen_stapel(projekt, "robo", rolle="Roboter", nur_ohne_ton=True)
    from core.dienste import ton_mcp
    r = json.loads(ton_mcp.aufruf("ton_sprechen", {"projekt": projekt, "stimme": "robo", "rolle": "Funker",
                                                   "angleichen": False})["content"][0]["text"])
    assert [g["line_id"] for g in r["gesprochen"]] == ["funk.01"] and not r["angeglichen"]


# ---------------------------------------------------------------------------------------------- Oberfläche
@pytest.fixture
def fenster_echt(ws, comfy, monkeypatch):  # noqa: F811
    """Hauptfenster mit echter Warteschlange (ComfyUI-Attrappe auf freiem Port)."""
    from app.hauptfenster import Hauptfenster
    from core.motoren.comfyui import ComfyUI
    from core.motoren.warteschlange import Warteschlange

    def fabrik(beob):
        return Warteschlange(comfy["dir"], beob, comfy=ComfyUI(comfy["dir"], port=comfy["port"]))
    f = Hauptfenster(warteschlange_fabrik=fabrik, autostart=False)
    f.resize(1500, 900)
    f.show()
    warte(sek=0.3)
    yield f
    f.close()
    f.deleteLater()
    warte(sek=0.2)


def test_oberflaeche_erzeugen_varianten_detail(fenster_echt, comfy):
    from app.ui.ton.erzeugen import GeraeuschDialog, neu_erzeugen
    from core.dienste import geraeusche, projekte, ton
    f = fenster_echt
    pid = projekte.anlegen("Tonwelt", "godot")["id"]
    f._projekte_laden()
    f.kontext.setze_projekt(pid)
    f.welt_setzen("ton")
    f.zeige("ton_uebersicht")
    dlg = GeraeuschDialog(f, beschreibung="schwere Stahltür, Knarzen")
    assert dlg.prompt.text() == "heavy steel door, creak" and dlg.varianten.value() == 3 and dlg.dauer.value() == 3.0
    dlg.prompt.setText("heavy steel door, creaking hinges")
    dlg.dauer.setValue(1.0)
    dd = dlg.daten()
    assert dd["prompt"] == "heavy steel door, creaking hinges" and dd["seed"] is None
    tid = neu_erzeugen(f, f.kontext, dd)
    assert warte(lambda: len(ton.lade(pid, tid)["versionen"]) == 3, 60)
    assert warte(lambda: not any(j.get("status") in ("wartend", "laeuft") for j in f.kontext.warteschlange.liste()), 20)
    ue = f.seiten["ton_uebersicht"]
    ue.neu()
    assert ue.anzahl() == 1 and any("3 Varianten" in x.text() for x in ue._zeilen[0].findChildren(type(ue.titel)))
    f.ton_oeffnen(tid)
    det = f.seiten["ton_detail"]
    assert det.b_erzeugen.isVisible() and det.b_variante.isEnabled()
    assert det.v_combo.itemText(0) == "v3 · Variante 3"
    det.variante_anlegen()
    assert warte(lambda: len(ton.lade(pid, tid)["versionen"]) == 4, 60)
    assert warte(lambda: det.version == 4, 10)
    assert geraeusche.varianten(pid, tid)[4] == [4]
    assert "Variante" in det.v_combo.currentText()


def test_oberflaeche_aufnahme_de_en_und_stapel(fenster, werkzeuge):  # noqa: F811
    from core.dienste import projekte, stimmen, ton
    f = fenster
    pid = projekte.anlegen("Sprachwelt", "godot")["id"]
    stimmen.stimme_synthetisch(pid, "Robo", "metallische Roboterstimme")
    ton.zeilen_setzen(pid, [{"line_id": "robo.01", "rolle": "Roboter", "text": "Systeme bereit"},
                            {"line_id": "robo.02", "rolle": "Roboter", "text": "Ladung erkannt"},
                            {"line_id": "robo.02", "rolle": "Roboter", "text": "Cargo detected", "sprache": "en"}])
    f._projekte_laden()
    f.kontext.setze_projekt(pid)
    f.zeige("ton_aufnahme")
    auf = f.seiten["ton_aufnahme"]
    auf.neu()
    assert len(auf._karten) == 3
    auf.nebeneinander.setChecked(True)
    assert len(auf._karten) == 3 and auf.spalte.count() == 2                 # zwei Reihen (je line_id)
    vorlage = next(z for z in ton.zeilen(pid) if z["line_id"] == "robo.01")
    auf.sprache_ergaenzen(vorlage, "en", "Systems ready")
    assert {(z["line_id"], z["sprache"]) for z in ton.zeilen(pid)} >= {("robo.01", "en"), ("robo.01", "de")}
    assert len(auf._karten) == 4 and auf.spalte.count() == 2
    auf.stimm_wahl.setCurrentIndex(auf.stimm_wahl.findData("robo"))
    assert auf.b_stapel.isEnabled()
    auf.stapel_sprechen("Roboter")
    assert warte(lambda: all(z.get("ton") for z in ton.zeilen(pid)), 60)
    assert warte(lambda: not stimmen.aktiver_lauf(), 10)
    assert len([x for x in _log(werkzeuge) if x["werkzeug"] == "qwen"]) == 2   # Erfinden + ein Stapel


# ---------------------------------------------------------------------------------------------- Repo
def test_neue_dateien_ohne_pfade_und_toene():
    neu = [PROG / "core" / "dienste" / "geraeusche.py", PROG / "core" / "dienste" / "ton_clip.py",
           PROG / "app" / "ui" / "ton" / "erzeugen.py", Path(__file__)]
    verboten = ["/" + "home" + "/", "/" + "media" + "/"]                   # so steht es in dieser Datei selbst nicht
    for p in neu:
        t = p.read_text(encoding="utf-8")
        assert not any(v in t for v in verboten), p
        assert not re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", t), p          # keine E-Mail-Adressen
    tonfiles = [p for p in PROG.rglob("*") if p.suffix.lower() in (".wav", ".flac", ".ogg", ".mp3")
                and ".venv" not in p.parts and "node_modules" not in p.parts]
    assert not tonfiles, tonfiles
    # Stabilität: die erzeugte Herkunft ist ein fester Name (Manifeste, Pakete)
    from core.dienste import geraeusche
    assert geraeusche.HERKUNFT == "stable_audio_3_small_sfx"
