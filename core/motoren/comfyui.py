"""ComfyUI-Steuerung: Start/Stopp, TRELLIS.2-Graph (Bild -> GLB), Freistellen. Nur stdlib, nur 127.0.0.1."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import socket
import shutil
import signal
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from . import gpu

# Grobe Erwartungsdauer je Auflösung (s) – nur für die Fortschrittsanzeige
ERWARTET_S = {512: 45, 1024: 70, 1536: 100}

# Standard und Rückfallkette bei Grafikspeicher-Mangel. Der Knoten Trellis2UpsampleStage erlaubt nur
# 1024–2048 (Schritt 128); alles darunter ist die 512er-Grundstufe ohne Hochstufung. 768 gibt es daher nicht.
STANDARD_AUFLOESUNG = 1024
START_ARGS: list[str] = []   # zusätzliche ComfyUI-Startflags (siehe Messung im Testbericht)
RUECKFALL = {2048: 1536, 1536: 1024, 1024: 512}


def naechste_stufe(aufloesung: int) -> int | None:
    """Eine Stufe tiefer (1536 -> 1024 -> 512); None, wenn es nicht weiter runtergeht."""
    a = int(aufloesung)
    if a <= 512:
        return None
    if a in RUECKFALL:
        return RUECKFALL[a]
    return 1024 if a > 1024 else 512


def ist_speichermangel(fehler: BaseException) -> bool:
    t = str(fehler).lower()
    return "out of memory" in t or "outofmemory" in t or "cuda" in t and "alloc" in t


# Zeitgrenzen gegen stilles Auslagern in den Systemspeicher (Messung 19./20.12.: normaler Schritt 3–10 s,
# ausgelagert ca. 100 s je Schritt)
SCHRITT_MAX_S = 45     # ein Sampler-Schritt
KNOTEN_MAX_S = 240     # ein Knoten ohne Fortschrittsmeldung (Decoder, Remesh …)

# Grenze für die Zahl aktiver Voxel (Zellen 16³) nach der Hochstufung. Der Decoder rechnet danach auf der vollen
# Oberfläche; Speicherbedarf ≈ Voxel × 256 Punkte × ca. 1,9 KB. Gemessen: 23 652 laufen (Mauer 1280, Spitze 9,77 GB), 34 669 nicht (Mauer 1536), 56 440 nicht (Kiste 1024).
VOXEL_GRENZE = 24000
# Bei 1024 ist die Oberfläche je Voxel kleiner: Tank (33 193 Voxel) lief bei 1024 mit 9,15 GB Spitze durch.
# Reicht es doch nicht, fängt der Speicher-Rückfall den Lauf ab.
VOXEL_GRENZE_JE_STUFE = {1024: 34000}


def sonde_stufen(gewuenscht: int) -> list[int]:
    """Stufen, die der Probelauf prüft: vom Wunsch in 128er-Schritten runter bis 1024."""
    g = int(round(int(gewuenscht) / 128)) * 128
    return list(range(min(2048, g), 1023, -128)) if g >= 1024 else []


def waehle_stufe(gewuenscht: int, voxel: dict[int, int], grenze: int | None = None) -> tuple[int, str]:
    """Höchste Stufe ≤ Wunsch, deren Voxelzahl unter der Grenze liegt; sonst 512. Gibt (stufe, grund) zurück.
    Fehlt die Messung für eine Stufe, gilt sie als nicht prüfbar und wird übersprungen."""
    if int(gewuenscht) < 1024:
        return 512, ""
    def g(st):
        return grenze if grenze is not None else VOXEL_GRENZE_JE_STUFE.get(int(st), VOXEL_GRENZE)
    for st in sorted(voxel, reverse=True):
        if st <= gewuenscht and voxel[st] <= g(st):
            return st, ("" if st == int(gewuenscht) else
                        f"{voxel.get(int(gewuenscht), max(voxel.values()))} aktive Voxel bei {gewuenscht}, Grenze {g(gewuenscht)}")
    return 512, f"auch bei {min(voxel) if voxel else 1024} zu viele aktive Voxel (Grenze {g(1024)})"


def rueckfall_hinweis(gewuenscht: int, ist: int, rueckfall: list[dict]) -> str:
    """Kurzer Klartext fürs Manifest, wenn nicht in der gewünschten Stufe gerechnet wurde."""
    if not rueckfall or int(ist) == int(gewuenscht):
        return ""
    art = rueckfall[-1].get("art")
    kopf = f"Gewünscht war Stufe {gewuenscht}, gerechnet wurde mit {ist}: "
    if art == "voxel":
        return kopf + "Das Motiv hat zu viele Details für den Grafikspeicher (10 GB), die Stufe wurde vorab gesenkt."
    if art == "zeit":
        return kopf + "Ein Schritt lief viel zu langsam (Grafikspeicher voll, die Karte lagerte aus), automatisch mit niedrigerer Stufe wiederholt."
    return kopf + "Der Grafikspeicher reichte nicht, automatisch mit niedrigerer Stufe wiederholt."


class KlartextFehler(RuntimeError):
    """Fehler, dessen Text schon für Timo formuliert ist (z. B. Geräusch erzeugen)."""


def klartext_fehler(e: BaseException) -> str:
    """Kurzer Satz für Timo; die Technik steht im Protokoll."""
    if isinstance(e, KlartextFehler):
        return str(e)
    if isinstance(e, ZeitgrenzeFehler) or ist_speichermangel(e):
        return "Die Grafikkarte hat für dieses Bild nicht genug Speicher, auch nicht in der kleinsten Stufe. Bitte ein einfacheres Bild versuchen."
    if isinstance(e, (FileNotFoundError, )):
        return "Eine benötigte Datei fehlt (zum Beispiel das Eingabebild)."
    return "Die Erzeugung ist fehlgeschlagen. Die Einzelheiten stehen im Protokoll."


class Abgebrochen(RuntimeError):
    pass


class ComfyFehler(RuntimeError):
    pass


class ZeitgrenzeFehler(ComfyFehler):
    """Ein Schritt dauerte viel zu lange (Hinweis auf Auslagern in den Systemspeicher)."""


def baue_graph(bildname: str, aufloesung: int = STANDARD_AUFLOESUNG, seed: int = 42, dreiecke: int = 300000,
               prefix: str = "knetomati") -> dict:
    """API-Graph wie werkstatt/skripte/testlauf.py, inkl. RemeshMesh vor Decimate (Pflicht, sonst Löcher)."""
    g = {
        "img": {"class_type": "LoadImage", "inputs": {"image": bildname}},
        "bgm": {"class_type": "LoadBackgroundRemovalModel", "inputs": {"bg_removal_name": "birefnet.safetensors"}},
        "bg": {"class_type": "RemoveBackground", "inputs": {"bg_removal_model": ["bgm", 0], "image": ["img", 0]}},
        "crop": {"class_type": "ImageCropToMask", "inputs": {"images": ["img", 0], "masks": ["bg", 0], "width": 1024,
                 "height": 1024, "pad_factor": 1.1, "grow_mask": 0, "background": "#000000"}},
        "dino": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": "dino_v3_vit_l.safetensors"}},
        "cond": {"class_type": "Trellis2Conditioning", "inputs": {"clip_vision_model": ["dino", 0], "image": ["crop", 0]}},
        "unet": {"class_type": "UNETLoader", "inputs": {"unet_name": "trellis_2_int8_convrot.safetensors", "weight_dtype": "default"}},
        "vs": {"class_type": "VAELoader", "inputs": {"vae_name": "trellis_2_shape_vae_bf16.safetensors"}},
        "vt": {"class_type": "VAELoader", "inputs": {"vae_name": "trellis_2_texture_vae_bf16.safetensors"}},
        "cfg1": {"class_type": "CFGOverride", "inputs": {"model": ["unet", 0], "cfg": 1, "start_percent": 0.667, "end_percent": 1}},
        "rs1": {"class_type": "RescaleCFG", "inputs": {"model": ["cfg1", 0], "multiplier": 0.7}},
        "ms1": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["rs1", 0], "shift": 5}},
        "cfg2": {"class_type": "CFGOverride", "inputs": {"model": ["unet", 0], "cfg": 1, "start_percent": 0.769, "end_percent": 1}},
        "rs2": {"class_type": "RescaleCFG", "inputs": {"model": ["cfg2", 0], "multiplier": 0.5}},
        # 1) Struktur
        "lat0": {"class_type": "EmptyTrellis2LatentStructure", "inputs": {"batch_size": 1}},
        "k1": {"class_type": "KSampler", "inputs": {"model": ["ms1", 0], "positive": ["cond", 0], "negative": ["cond", 1],
               "latent_image": ["lat0", 0], "seed": seed + 14, "steps": 12, "cfg": 7.5, "sampler_name": "euler",
               "scheduler": "normal", "denoise": 1}},
        "vox": {"class_type": "VaeDecodeStructureTrellis2", "inputs": {"samples": ["k1", 0], "vae": ["vs", 0], "resolution": "32"}},
        # 2) Form
        "ss": {"class_type": "Trellis2ShapeStage", "inputs": {"positive": ["cond", 0], "negative": ["cond", 1], "voxel": ["vox", 0]}},
        "k2": {"class_type": "KSampler", "inputs": {"model": ["rs2", 0], "positive": ["ss", 0], "negative": ["ss", 1],
               "latent_image": ["ss", 2], "seed": seed, "steps": 20, "cfg": 7.5, "sampler_name": "euler",
               "scheduler": "normal", "denoise": 1}},
    }
    form = ["k2", 0]
    aufloesung = 512 if int(aufloesung) < 1024 else min(2048, int(round(int(aufloesung) / 128)) * 128)
    if aufloesung > 512:  # Hochstufung (Knoten: 1024–2048, Schritt 128)
        g["up"] = {"class_type": "Trellis2UpsampleStage", "inputs": {"positive": ["cond", 0], "negative": ["cond", 1],
                   "shape_latent": ["k2", 0], "vae": ["vs", 0], "target_resolution": int(aufloesung)}}
        g["k3"] = {"class_type": "KSampler", "inputs": {"model": ["rs2", 0], "positive": ["up", 0], "negative": ["up", 1],
                   "latent_image": ["up", 2], "seed": seed, "steps": 12, "cfg": 7.5, "sampler_name": "euler",
                   "scheduler": "simple", "denoise": 1}}
        form = ["k3", 0]
    g.update({
        "dshape": {"class_type": "VaeDecodeShapeTrellis", "inputs": {"samples": form, "vae": ["vs", 0]}},
        # 3) Textur
        "ts": {"class_type": "Trellis2TextureStage", "inputs": {"positive": ["cond", 0], "negative": ["cond", 1], "shape_latent": form}},
        "k4": {"class_type": "KSampler", "inputs": {"model": ["unet", 0], "positive": ["ts", 0], "negative": ["ts", 1],
               "latent_image": ["ts", 2], "seed": seed + 1, "steps": 12, "cfg": 1, "sampler_name": "euler",
               "scheduler": "normal", "denoise": 1}},
        "dtex": {"class_type": "VaeDecodeTextureTrellis", "inputs": {"samples": ["k4", 0], "vae": ["vt", 0], "shape_subdivides": ["dshape", 1]}},
        # Pflicht: Remesh vor Decimate (sonst Löcher), dann Reduktion auf die Ziel-Dreiecke
        "remesh": {"class_type": "RemeshMesh", "inputs": {"mesh": ["dshape", 0], "resolution": 768, "sign_mode": "solid",
                   "sign_mode.fill": 20.0, "sign_mode.qef": False, "band": 1.0, "project_back": 0.0, "fix_poles": False,
                   "smooth_iters": 20, "drop_small_components": 0.01, "precluster_max_verts": 20000000}},
        "dec": {"class_type": "DecimateMesh", "inputs": {"mesh": ["remesh", 0], "target_face_count": int(dreiecke), "placement_mode": "midpoint"}},
        "smooth": {"class_type": "MeshSmoothNormals", "inputs": {"mesh": ["dec", 0], "crease_angle": 180.0}},
        "paint": {"class_type": "PaintMesh", "inputs": {"mesh": ["smooth", 0], "voxel_colors": ["dtex", 0]}},
        "save": {"class_type": "SaveGLB", "inputs": {"mesh": ["paint", 0], "filename_prefix": prefix}},
    })
    return g


SONDE_STUFEN = (1536, 1280, 1024)


def baue_graph_sonde(bildname: str, stufen=SONDE_STUFEN, seed: int = 42) -> dict:
    """Probelauf: nur Bild -> Struktur -> Form 512 -> Hochstufung je Stufe, dahinter je ein Textknoten mit der Zahl
    aktiver Voxel (coord_counts). Die Knoten bis k2 sind identisch zum Hauptgraphen, ComfyUI nimmt sie danach
    aus dem Zwischenspeicher."""
    voll = baue_graph(bildname, 1024, seed)
    bis_k2 = ("img", "bgm", "bg", "crop", "dino", "cond", "unet", "vs", "cfg1", "rs1", "ms1", "cfg2", "rs2", "lat0",
              "k1", "vox", "ss", "k2")
    g = {k: voll[k] for k in bis_k2}
    for r in stufen:
        g[f"up{r}"] = {"class_type": "Trellis2UpsampleStage", "inputs": {"positive": ["cond", 0], "negative": ["cond", 1],
                       "shape_latent": ["k2", 0], "vae": ["vs", 0], "target_resolution": int(r)}}
        g[f"txt{r}"] = {"class_type": "PreviewAny", "inputs": {"source": [f"up{r}", 2]}}
    return g


def voxel_zahlen(eintrag: dict) -> dict[int, int]:
    """Liest aus dem History-Eintrag der Sonde {stufe: aktive Voxel}."""
    import re
    erg = {}
    for knoten, ausgabe in eintrag.get("outputs", {}).items():
        if not knoten.startswith("txt"):
            continue
        text = " ".join(str(t) for t in ausgabe.get("text", []))
        m = re.search(r"coord_counts['\"]?\s*:\s*tensor\(\[\s*(\d+)", text)
        if m:
            erg[int(knoten[3:])] = int(m.group(1))
    return erg


def baue_graph_freistellen(bildname: str, prefix: str) -> dict:
    """BiRefNet -> PNG mit Alpha. JoinImageWithAlpha erwartet 1 = durchsichtig, BiRefNet liefert 1 = Vordergrund."""
    return {
        "img": {"class_type": "LoadImage", "inputs": {"image": bildname}},
        "bgm": {"class_type": "LoadBackgroundRemovalModel", "inputs": {"bg_removal_name": "birefnet.safetensors"}},
        "bg": {"class_type": "RemoveBackground", "inputs": {"bg_removal_model": ["bgm", 0], "image": ["img", 0]}},
        "inv": {"class_type": "InvertMask", "inputs": {"mask": ["bg", 0]}},
        "join": {"class_type": "JoinImageWithAlpha", "inputs": {"image": ["img", 0], "alpha": ["inv", 0]}},
        "save": {"class_type": "SaveImage", "inputs": {"images": ["join", 0], "filename_prefix": prefix}},
    }


class _Lauscher(threading.Thread):
    """Minimaler WebSocket-Client (nur lesen): merkt sich, wann ComfyUI zuletzt Fortschritt gemeldet hat.
    Fällt er aus, bleibt `ok` falsch und es gilt nur die Gesamtgrenze."""

    def __init__(self, port: int, client_id: str):
        super().__init__(daemon=True)
        self.port, self.client_id = port, client_id
        self.ok = False
        self.stopp = False
        self.knoten: str | None = None
        self.seit = time.time()       # Zeit des letzten Fortschritts oder Knotenwechsels
        self.sampler = False          # läuft gerade ein Sampler (Schrittmeldungen)?
        self.letzter_schritt = ""     # z. B. "k3 4/12"

    def _lesen(self, sock, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            teil = sock.recv(n - len(buf))
            if not teil:
                raise ConnectionError("ws zu")
            buf += teil
        return buf

    def run(self) -> None:
        try:
            sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
            sock.settimeout(1.0)
            key = base64.b64encode(os.urandom(16)).decode()
            sock.sendall((f"GET /ws?clientId={self.client_id} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
                          f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                          "Sec-WebSocket-Version: 13\r\n\r\n").encode())
            kopf = b""
            while b"\r\n\r\n" not in kopf:
                kopf += sock.recv(1024)
            if b" 101 " not in kopf.split(b"\r\n", 1)[0]:
                return
            rest = kopf.split(b"\r\n\r\n", 1)[1]
            self.ok = True
            puffer = rest
            while not self.stopp:
                try:
                    while len(puffer) < 2:
                        puffer += sock.recv(65536)
                    b1, b2 = puffer[0], puffer[1]
                    laenge, off = b2 & 0x7F, 2
                    if laenge == 126:
                        while len(puffer) < 4:
                            puffer += sock.recv(65536)
                        laenge, off = struct.unpack(">H", puffer[2:4])[0], 4
                    elif laenge == 127:
                        while len(puffer) < 10:
                            puffer += sock.recv(65536)
                        laenge, off = struct.unpack(">Q", puffer[2:10])[0], 10
                    while len(puffer) < off + laenge:
                        puffer += sock.recv(1 << 20)
                    nutz, puffer = puffer[off:off + laenge], puffer[off + laenge:]
                except socket.timeout:
                    continue
                if (b1 & 0x0F) == 1:
                    self._nachricht(nutz)
                elif (b1 & 0x0F) == 8:
                    return
        except Exception:  # noqa: BLE001
            self.ok = False

    def _nachricht(self, roh: bytes) -> None:
        try:
            m = json.loads(roh.decode("utf-8", "replace"))
        except ValueError:
            return
        t, d = m.get("type"), m.get("data") or {}
        if t == "executing":
            self.knoten, self.seit, self.sampler = d.get("node"), time.time(), False
        elif t == "progress":
            self.knoten = d.get("node") or self.knoten
            self.seit, self.sampler = time.time(), True
            self.letzter_schritt = f"{self.knoten} {d.get('value')}/{d.get('max')}"


class ComfyUI:
    def __init__(self, werkstatt: Path, port: int = 8188, start_args: list[str] | None = None):
        self.werkstatt = Path(werkstatt)
        self.start_args = list(START_ARGS if start_args is None else start_args)
        self.port = port
        self.url = f"http://127.0.0.1:{port}"
        self._proc: subprocess.Popen | None = None
        self._log = None

    # ---------- Prozess ----------
    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc else None

    def laeuft(self) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/system_stats", timeout=3):
                return True
        except Exception:
            return False

    def starten(self, timeout=120) -> None:
        if self.laeuft():
            return
        comfy = self.werkstatt / "comfyui"
        py = comfy / ".venv" / "bin" / "python"
        if not py.is_file():
            raise ComfyFehler(f"ComfyUI-Python fehlt: {py}")
        logdir = self.werkstatt / "logs"
        logdir.mkdir(parents=True, exist_ok=True)
        ausgabe = self.werkstatt / "daten" / "comfy-out"
        ausgabe.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env.setdefault("HF_HOME", str(self.werkstatt / "cache" / "hf"))
        cmd = [str(py), "main.py", "--listen", "127.0.0.1", "--port", str(self.port), "--disable-auto-launch",
               "--extra-model-paths-config", str(comfy / "extra_model_paths.yaml"),
               "--output-directory", str(ausgabe), *self.start_args]
        self._log = open(logdir / "comfyui.log", "ab")
        self._proc = subprocess.Popen(cmd, cwd=str(comfy), env=env, stdout=self._log, stderr=subprocess.STDOUT,
                                      start_new_session=True)
        ende = time.time() + timeout
        while time.time() < ende:
            if self._proc.poll() is not None:
                raise ComfyFehler(f"ComfyUI beendete sich sofort (Code {self._proc.returncode}); siehe {logdir / 'comfyui.log'}")
            if self.laeuft():
                return
            time.sleep(1)
        self.stoppen()
        raise ComfyFehler(f"ComfyUI nicht bereit nach {timeout} s")

    def stoppen(self) -> None:
        p = self._proc
        if p is not None and p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                p.wait(timeout=20)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.wait(timeout=10)
        self._proc = None
        if self._log:
            self._log.close()
            self._log = None

    # ---------- HTTP ----------
    def _post(self, pfad: str, daten: bytes, ctype="application/json", timeout=60):
        r = urllib.request.Request(self.url + pfad, data=daten, headers={"Content-Type": ctype})
        with urllib.request.urlopen(r, timeout=timeout) as a:
            txt = a.read()
        return json.loads(txt) if txt else {}

    def _get(self, pfad: str, timeout=30):
        with urllib.request.urlopen(self.url + pfad, timeout=timeout) as a:
            return json.load(a)

    def freigeben(self) -> None:
        try:
            self._post("/free", json.dumps({"unload_models": True, "free_memory": True}).encode())
        except Exception:
            pass

    def _hochladen(self, bild: Path) -> str:
        grenze = uuid.uuid4().hex
        bild = Path(bild)
        inhalt = bild.read_bytes()
        # eindeutiger Name (Inhalts-Hash), sonst überschreiben sich gleichnamige Bilder (z. B. referenz.png)
        name = f"{re.sub(r'[^A-Za-z0-9_-]', '_', bild.stem)[:40]}_{hashlib.sha1(inhalt).hexdigest()[:10]}{bild.suffix}"
        mime = "image/jpeg" if bild.suffix.lower() in (".jpg", ".jpeg") else "image/webp" if bild.suffix.lower() == ".webp" else "image/png"
        koerper = (f"--{grenze}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
                   f"Content-Type: {mime}\r\n\r\n").encode() + inhalt + \
                  (f"\r\n--{grenze}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--{grenze}--\r\n").encode()
        return self._post("/upload/image", koerper, f"multipart/form-data; boundary={grenze}")["name"]

    def _ausfuehren(self, graph: dict, erwartet_s: float, fortschritt=None, abbrechen=None) -> tuple[dict, int]:
        """Schickt den Graphen, wartet auf Ende. Gibt (history-Eintrag, VRAM-Spitze MB) zurück."""
        spitze = [0]
        laeuft = [True]
        client_id = uuid.uuid4().hex
        lauscher = _Lauscher(self.port, client_id)
        lauscher.start()

        def messen():
            while laeuft[0]:
                spitze[0] = max(spitze[0], gpu.status().get("belegt_mb", 0))
                time.sleep(0.5)

        threading.Thread(target=messen, daemon=True).start()
        try:
            try:
                pid = self._post("/prompt", json.dumps({"prompt": graph, "client_id": client_id}).encode())["prompt_id"]
            except urllib.error.HTTPError as e:
                raise ComfyFehler("ComfyUI lehnte den Graphen ab: " + e.read().decode(errors="replace")[:1500])
            t0 = time.time()
            while True:
                if abbrechen and abbrechen():
                    try:
                        self._post("/interrupt", b"{}")
                    except Exception:
                        pass
                    raise Abgebrochen("Abgebrochen")
                h = self._get(f"/history/{pid}")
                if pid in h:
                    st = h[pid].get("status", {})
                    if st.get("status_str") == "error" or st.get("completed"):
                        break
                if lauscher.ok:
                    still = time.time() - lauscher.seit
                    grenze = SCHRITT_MAX_S if lauscher.sampler else KNOTEN_MAX_S
                    if still > grenze and time.time() - t0 > 5:
                        try:
                            self._post("/interrupt", b"{}")
                        except Exception:
                            pass
                        raise ZeitgrenzeFehler(
                            f"Zeitgrenze: {round(still)} s ohne Fortschritt bei Knoten {lauscher.knoten} "
                            f"({lauscher.letzter_schritt}, Grenze {grenze} s) – vermutlich ausgelagert")
                if fortschritt:
                    dauer = time.time() - t0
                    fortschritt("KI rechnet …", min(0.95, dauer / max(erwartet_s, 1)))
                time.sleep(1.5)
        finally:
            laeuft[0] = False
            lauscher.stopp = True
        eintrag = h[pid]
        st = eintrag.get("status", {})
        if st.get("status_str") == "error":
            meldung = ""
            for m in st.get("messages", []):
                if m[0] in ("execution_error", "execution_interrupted"):
                    meldung = str(m[1].get("exception_message", m[1]))[:1500]
            raise ComfyFehler("ComfyUI-Fehler: " + meldung)
        return eintrag, spitze[0]

    def _ergebnisdatei(self, eintrag: dict, ziel: Path, endungen: tuple[str, ...]) -> Path:
        ziel = Path(ziel)
        ziel.parent.mkdir(parents=True, exist_ok=True)
        for ausgabe in eintrag.get("outputs", {}).values():
            for liste in ausgabe.values():
                if not isinstance(liste, list):
                    continue
                for d in liste:
                    if isinstance(d, dict) and str(d.get("filename", "")).lower().endswith(endungen):
                        sub = d.get("subfolder", "")
                        lokal = self.werkstatt / "daten" / "comfy-out" / sub / d["filename"]
                        if lokal.is_file():
                            shutil.move(str(lokal), str(ziel))
                        else:
                            q = urllib.parse.urlencode({"filename": d["filename"], "subfolder": sub, "type": d.get("type", "output")})
                            with urllib.request.urlopen(f"{self.url}/view?{q}", timeout=120) as a, open(ziel, "wb") as f:
                                shutil.copyfileobj(a, f)
                        return ziel
        raise ComfyFehler("ComfyUI lieferte keine Ergebnisdatei")

    # ---------- Aufgaben ----------
    def bild_zu_3d(self, bild: Path, ziel_glb: Path, aufloesung=STANDARD_AUFLOESUNG, seed=42, dreiecke=300000,
                   fortschritt=None, abbrechen=None) -> dict:
        """Bild -> GLB (TRELLIS.2). Ergebnis {dauer_s, vram_spitze_mb, datei}."""
        t0 = time.time()
        if fortschritt:
            fortschritt("Bild wird übergeben …", 0.0)
        name = self._hochladen(Path(bild))
        graph = baue_graph(name, aufloesung, seed, dreiecke, prefix="knetomati_" + uuid.uuid4().hex[:8])
        eintrag, spitze = self._ausfuehren(graph, ERWARTET_S.get(aufloesung, 100), fortschritt, abbrechen)
        datei = self._ergebnisdatei(eintrag, Path(ziel_glb), (".glb",))
        if fortschritt:
            fortschritt("Fertig", 1.0)
        return {"dauer_s": round(time.time() - t0, 1), "vram_spitze_mb": spitze, "datei": str(datei)}

    def sonde(self, bild: Path, stufen=SONDE_STUFEN, seed: int = 42, abbrechen=None) -> dict[int, int]:
        """Zahl aktiver Voxel je Zielstufe, ohne die schwere Form-/Textur-Rechnung."""
        name = self._hochladen(Path(bild))
        eintrag, _ = self._ausfuehren(baue_graph_sonde(name, stufen, seed), 60, None, abbrechen)
        return voxel_zahlen(eintrag)

    def freistellen(self, bild: Path, ziel_png: Path) -> Path:
        name = self._hochladen(Path(bild))
        eintrag, _ = self._ausfuehren(baue_graph_freistellen(name, "knetomati_frei_" + uuid.uuid4().hex[:8]), 15)
        return self._ergebnisdatei(eintrag, Path(ziel_png), (".png",))
