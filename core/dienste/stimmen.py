"""Stimmen (AU2): Zielstimmen, Stimmumwandlung (Seed-VC), Sprachausgabe (Qwen3-TTS) und Entrauschen (deep-filter).

Alles ohne Qt. Die KI-Werkzeuge laufen **immer als eigene Prozesse** mit eigener Python-Umgebung:
- Seed-VC ist GPL-3.0 und wird nie in den App-Prozess importiert, sondern über ``inference.py`` aufgerufen.
- Qwen3-TTS (Apache-2.0) läuft über das Hilfsskript ``werkzeuge/stimmen/qwen_sprechen.py`` in seiner venv.
- deep-filter ist ein eigenes Programm (CPU).

Die Pfade sind einstellbar (``<werkstatt>/daten/ton_werkzeuge.json`` bzw. Umgebungsvariablen, siehe ``WERKZEUG_ENV``).
Fehlt ein Werkzeug, gibt es eine freundliche Meldung (``WerkzeugFehlt``) statt eines Absturzes.

**GPU:** Vor jedem GPU-Lauf wird geprüft, ob die GPU frei ist (keine Sperre ``/tmp/knetomati_gpu.lock``, kein ComfyUI
auf Port 8188, kein fremder Rechenprozess über 2 GB). Ist sie belegt, wird gewartet (abbrechbar) – fremde Prozesse
werden nie beendet. Während des Laufs hält Knet-O-MatI die Sperre selbst.

**Zielstimmen** liegen pro Projekt (``ton/stimmen/<id>/``) oder global in der Werkstatt (``daten/stimmen/<id>/``) –
nie im Programm-Repo::

    stimme.json   {id, name, art: person|synthetisch, ort, erstellt, beschreibung, sprache, referenz, referenz_laenge_s,
                   referenz_sha256, kennzeichen ("synthetisch" bei erfundenen Stimmen),
                   einwilligung {person, datum, zweck, erteilt, nachweis?, widerrufen?}   (nur art person)
                   herkunft {werkzeug, modell, lizenz, instruct, text, seed}               (nur art synthetisch)}
    referenz.wav  5–30 s, 48 kHz mono

Eine Stimme einer echten Person ist nur mit dokumentierter Einwilligung (wer, wann, wofür) verwendbar. Die
Beispielstimmen aus ``seedvc/examples/`` (echte fremde Personen) werden nie angeboten und als Quelle abgelehnt.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from core import pfade
from core.dienste import _datei as d

STIMM_ARTEN = ("person", "synthetisch")
ART_TEXT = {"person": "Aufnahme einer Person", "synthetisch": "synthetisch"}
REF_MIN_S, REF_MAX_S = 5.0, 30.0
GLOBAL = "global:"
SPERRE_STANDARD = "/tmp/knetomati_gpu.lock"
COMFY_PORT = 8188
FREMD_MB = 2048
WARTE_TAKT_S = 2.0
PROBETEXT = {"de": "Hallo, das ist meine Stimme. Ich spreche ein paar ruhige Sätze, damit man den Klang gut hört. "
                   "Eins, zwei, drei – alles bereit.",
             "en": "Hello, this is my voice. I am saying a few calm sentences so the sound can be heard clearly. "
                   "One, two, three – all set."}
QWEN_SPRACHE = {"de": "German", "en": "English"}
QWEN_LIZENZ = "Apache-2.0"
SEEDVC_LIZENZ = "GPL-3.0 (eigener Prozess)"

# Regler der Umwandlung: Schlüssel -> (Anzeige, min, max, Standard, Schritt, Einheit, Erklärung)
UMWANDLUNG_REGLER = {
    "diffusion_steps": ("Sorgfalt (Rechenschritte)", 4, 60, 25, 1, "Schritte",
                        "Mehr Schritte klingen sauberer, dauern aber länger. 10 reicht zum Probehören, 25–30 ist gut."),
    "cfg_rate": ("Nähe zur Zielstimme", 0.0, 1.0, 0.7, 0.05, "",
                 "Wie stark sich das Ergebnis an die Zielstimme anlehnt. Höher = ähnlicher, zu hoch kann künstlich klingen."),
    "tonhoehe_hs": ("Tonhöhe danach", -12, 12, 0, 1, "Halbtöne",
                    "Macht die fertige Stimme höher oder tiefer. Die Klangfarbe bleibt dabei erhalten."),
}


class WerkzeugFehlt(RuntimeError):
    """Ein KI-Werkzeug (Seed-VC, Qwen3-TTS, deep-filter) ist nicht eingerichtet – Text ist für Menschen gedacht."""


class GpuBelegt(RuntimeError):
    """Die GPU ist belegt und die Wartezeit ist abgelaufen."""


class Abgebrochen(RuntimeError):
    """Der Lauf wurde abgebrochen."""


class NichtErlaubt(PermissionError):
    """Stimme ohne Einwilligung, Beispielstimme o. ä."""


# ---------------------------------------------------------------------------------------------- Werkzeug-Pfade
WERKZEUG_ENV = {"seedvc": "KNETOMATI_SEEDVC", "qwentts": "KNETOMATI_QWENTTS", "qwen_modell": "KNETOMATI_QWEN_MODELL",
                "deep_filter": "KNETOMATI_DEEPFILTER"}
WERKZEUG_TEXT = {"seedvc": "Seed-VC (Stimmumwandlung)", "qwentts": "Qwen3-TTS (Sprachausgabe)",
                 "qwen_modell": "Qwen3-TTS-Modell (VoiceDesign)", "deep_filter": "deep-filter (Entrauschen)"}


def _konfig_pfad() -> Path:
    return pfade.daten() / "ton_werkzeuge.json"


def _konfig() -> dict:
    k = d.json_lesen(_konfig_pfad(), {}) or {}
    return k if isinstance(k, dict) else {}


def werkzeuge() -> dict:
    """Pfade der Werkzeuge: Standard in der Werkstatt, überschrieben von ton_werkzeuge.json, dann von Umgebungsvariablen.

    {seedvc: Ordner, qwentts: Ordner, qwen_modell: Ordner, deep_filter: Programm, entrauschen: bool}"""
    w = pfade.werkstatt()
    qw = w / "audio" / "qwentts"
    df = w / "bin" / "deep-filter"
    out = {"seedvc": str(w / "audio" / "seedvc"), "qwentts": str(qw),
           "qwen_modell": str(qw / "modelle" / "Qwen3-TTS-12Hz-1.7B-VoiceDesign"),
           "deep_filter": str(df) if df.exists() else (shutil.which("deep-filter") or str(df)),
           "entrauschen": True}
    k = _konfig()
    for key in WERKZEUG_ENV:
        if isinstance(k.get(key), str) and k[key].strip():
            out[key] = str(Path(k[key].strip()).expanduser())
    if isinstance(k.get("entrauschen"), bool):
        out["entrauschen"] = k["entrauschen"]
    for key, env in WERKZEUG_ENV.items():
        if os.environ.get(env):
            out[key] = str(Path(os.environ[env]).expanduser())
    eigenes_modell = str(k.get("qwen_modell") or "").strip() or os.environ.get(WERKZEUG_ENV["qwen_modell"])
    if not eigenes_modell:                       # Modell folgt dem Qwen-Ordner, solange es nicht eigens gesetzt ist
        out["qwen_modell"] = str(Path(out["qwentts"]) / "modelle" / "Qwen3-TTS-12Hz-1.7B-VoiceDesign")
    return out


def werkzeuge_setzen(**werte) -> dict:
    """Pfade (seedvc, qwentts, qwen_modell, deep_filter) bzw. ``entrauschen`` speichern. Leerer Wert = Standard."""
    k = _konfig()
    for key, v in werte.items():
        if key == "entrauschen":
            k[key] = bool(v)
        elif key in WERKZEUG_ENV:
            if v in (None, "") or not str(v).strip():
                k.pop(key, None)
            else:
                k[key] = str(v).strip()
    d.json_schreiben(_konfig_pfad(), k)
    return werkzeuge()


def _seedvc_python(w: dict) -> Path:
    return Path(w["seedvc"]) / ".venv" / "bin" / "python"


def _qwen_python(w: dict) -> Path:
    return Path(w["qwentts"]) / ".venv" / "bin" / "python"


def werkzeug_status() -> dict:
    """{seedvc|qwentts|deep_filter: {ok, pfad, text}} – Text in Alltagssprache, ohne Absturz."""
    w = werkzeuge()
    out = {}
    sv = Path(w["seedvc"])
    if not (sv / "inference.py").is_file():
        out["seedvc"] = {"ok": False, "pfad": str(sv), "text": f"Seed-VC fehlt (kein inference.py in „{sv}“)."}
    elif not _seedvc_python(w).exists():
        out["seedvc"] = {"ok": False, "pfad": str(sv), "text": "Seed-VC ist da, aber seine Python-Umgebung (.venv) fehlt."}
    else:
        out["seedvc"] = {"ok": True, "pfad": str(sv), "text": "bereit"}
    qm = Path(w["qwen_modell"])
    if not _qwen_python(w).exists():
        out["qwentts"] = {"ok": False, "pfad": w["qwentts"], "text": f"Qwen3-TTS fehlt (keine .venv in „{w['qwentts']}“)."}
    elif not (qm / "config.json").is_file():
        out["qwentts"] = {"ok": False, "pfad": str(qm), "text": f"Das Qwen-Modell fehlt („{qm}“)."}
    elif not _qwen_skript().is_file():
        out["qwentts"] = {"ok": False, "pfad": str(_qwen_skript()), "text": "Hilfsskript für Qwen fehlt im Programm."}
    else:
        out["qwentts"] = {"ok": True, "pfad": w["qwentts"], "text": "bereit"}
    df = Path(w["deep_filter"])
    if df.is_file() and os.access(df, os.X_OK):
        out["deep_filter"] = {"ok": True, "pfad": str(df), "text": "bereit"}
    else:
        out["deep_filter"] = {"ok": False, "pfad": str(df),
                              "text": "deep-filter fehlt – entrauscht wird dann mit dem einfachen ffmpeg-Filter (afftdn)."}
    return out


def _brauche(name: str) -> dict:
    st = werkzeug_status()[name]
    if not st["ok"]:
        raise WerkzeugFehlt(st["text"] + " Pfad einstellen: Ton kneten → Stimmen → „Werkzeuge …“.")
    return werkzeuge()


def _qwen_skript() -> Path:
    return Path(__file__).resolve().parents[2] / "werkzeuge" / "stimmen" / "qwen_sprechen.py"


def _env_kind(w: dict, extra: dict | None = None) -> dict:
    """Umgebung für die Unterprozesse: offline (nichts nachladen), Caches in der Werkstatt."""
    env = dict(os.environ)
    for k in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "QT_QPA_PLATFORM"):
        env.pop(k, None)
    env["HF_HUB_OFFLINE"] = "1"
    env["TRANSFORMERS_OFFLINE"] = "1"
    env["XDG_CACHE_HOME"] = str(pfade.werkstatt() / "cache" / "xdg")
    env["PYTHONUNBUFFERED"] = "1"
    env.update(extra or {})
    return env


# ---------------------------------------------------------------------------------------------- Lauf (Fortschritt, Abbruch)
class Lauf:
    """Zustand eines langen Laufs, threadsicher lesbar: ``text``, ``anteil`` (0…1), ``abbrechen()``.

    ``beobachter(text, anteil)`` wird bei jeder Meldung gerufen (aus dem Arbeits-Thread). ``max_warten_s``: wie lange
    höchstens auf eine freie GPU gewartet wird (None = bis zum Abbruch)."""

    def __init__(self, beobachter=None, max_warten_s: float | None = None):
        self.text = ""
        self.anteil = 0.0
        self.wartet = False
        self.beobachter = beobachter
        self.max_warten_s = max_warten_s
        self._abbruch = threading.Event()
        self._proc: subprocess.Popen | None = None
        self._sperre = threading.Lock()

    def melde(self, text: str, anteil: float | None = None, wartet: bool = False):
        self.text = text
        self.wartet = wartet
        if anteil is not None:
            self.anteil = max(0.0, min(1.0, float(anteil)))
        if self.beobachter:
            try:
                self.beobachter(self.text, self.anteil)
            except Exception:  # noqa: BLE001
                pass

    @property
    def abgebrochen(self) -> bool:
        return self._abbruch.is_set()

    def pruefen(self):
        if self._abbruch.is_set():
            raise Abgebrochen("Abgebrochen")

    def abbrechen(self):
        """Bricht ab. Ein laufender eigener Unterprozess (eigene Prozessgruppe) wird beendet – nie ein fremder."""
        self._abbruch.set()
        with self._sperre:
            p = self._proc
        if p is not None and p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass


_AKTIV: Lauf | None = None
_AKTIV_SPERRE = threading.Lock()


def aktiver_lauf() -> Lauf | None:
    return _AKTIV


def _einzeln(lauf: Lauf):
    """Im selben Programm läuft höchstens ein GPU-Lauf gleichzeitig."""
    global _AKTIV
    with _AKTIV_SPERRE:
        if _AKTIV is not None and _AKTIV is not lauf:
            raise GpuBelegt("Es läuft schon eine Stimmumwandlung bzw. Sprachausgabe – bitte warten oder abbrechen.")
        _AKTIV = lauf


def _einzeln_ende(lauf: Lauf):
    global _AKTIV
    with _AKTIV_SPERRE:
        if _AKTIV is lauf:
            _AKTIV = None


# ---------------------------------------------------------------------------------------------- GPU-Sperre
def sperre_pfad() -> Path:
    return Path(os.environ.get("KNETOMATI_GPU_SPERRE") or SPERRE_STANDARD)


def comfy_laeuft() -> bool:
    """Lauscht etwas auf Port 8188 (ComfyUI)? Erst ``ss -ltn``, sonst Verbindungsversuch."""
    ss = shutil.which("ss")
    if ss:
        try:
            r = subprocess.run([ss, "-ltn"], capture_output=True, text=True, timeout=5)
            if r.returncode == 0:
                return any(f":{COMFY_PORT} " in z or z.rstrip().endswith(f":{COMFY_PORT}") for z in r.stdout.splitlines())
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        with socket.create_connection(("127.0.0.1", COMFY_PORT), timeout=0.5):
            return True
    except OSError:
        return False


def _gpu_fremde() -> list[dict]:
    from core.motoren import gpu
    try:
        return gpu.fremde_prozesse((), FREMD_MB)
    except Exception:  # noqa: BLE001
        return []


def gpu_belegt_grund() -> str:
    """Leer, wenn die GPU frei ist – sonst ein Satz, warum nicht."""
    sp = sperre_pfad()
    if sp.exists():
        try:
            info = json.loads(sp.read_text(encoding="utf-8") or "{}")
        except (OSError, ValueError):
            info = {}
        if _eigene_tote_sperre(info):
            try:
                sp.unlink()
            except OSError:
                pass
        else:
            wer = info.get("wer") or "unbekannt"
            return f"GPU-Sperre gesetzt von „{wer}“" + (f" seit {info['seit']}" if info.get("seit") else "")
    if comfy_laeuft():
        return "ComfyUI läuft (Port 8188) – Knet-O-MatI knetet gerade oder jemand anderes nutzt die GPU"
    fremd = _gpu_fremde()
    if fremd:
        return "GPU belegt durch " + ", ".join(f"{p['name'].rsplit('/', 1)[-1]} ({p['mb']} MB)" for p in fremd)
    return ""


def _eigene_tote_sperre(info: dict) -> bool:
    """Nur eine Sperre, die Knet-O-MatI selbst gesetzt hat und deren Prozess nicht mehr lebt, darf weg."""
    if not str(info.get("wer") or "").startswith("Knet-O-MatI") or not isinstance(info.get("pid"), int):
        return False
    try:
        os.kill(info["pid"], 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


class GpuSperre:
    """``with GpuSperre("Seed-VC", lauf): …`` – wartet, bis die GPU frei ist (abbrechbar), setzt dann die Sperre."""

    def __init__(self, zweck: str, lauf: Lauf | None = None):
        self.zweck = zweck
        self.lauf = lauf or Lauf()
        self._gesetzt = False

    def __enter__(self):
        t0 = time.time()
        sp = sperre_pfad()
        while True:
            self.lauf.pruefen()
            grund = gpu_belegt_grund()
            if not grund:
                try:
                    fd = os.open(sp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
                except FileExistsError:
                    grund = "GPU-Sperre wurde gerade von jemand anderem gesetzt"
                else:
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        json.dump({"wer": f"Knet-O-MatI {self.zweck}", "seit": d.jetzt(), "pid": os.getpid()}, f)
                    self._gesetzt = True
                    return self
            mw = self.lauf.max_warten_s
            if mw is not None and time.time() - t0 >= mw:
                raise GpuBelegt(f"Die GPU ist belegt: {grund}. Bitte später noch einmal versuchen.")
            self.lauf.melde(f"⏳ Wartet auf die GPU – {grund}", wartet=True)
            self.lauf._abbruch.wait(WARTE_TAKT_S)

    def __exit__(self, *_):
        if not self._gesetzt:
            return False
        sp = sperre_pfad()
        try:
            info = json.loads(sp.read_text(encoding="utf-8") or "{}")
            if info.get("pid") == os.getpid():
                sp.unlink()
        except (OSError, ValueError):
            pass
        self._gesetzt = False
        return False


# ---------------------------------------------------------------------------------------------- Unterprozess
def _prozess(lauf: Lauf, cmd: list[str], cwd: Path, env: dict, erwartet_s: float, von: float, bis: float,
             text: str, protokoll: Path) -> None:
    """Startet ``cmd`` als eigene Prozessgruppe, meldet geschätzten Fortschritt, bricht auf Wunsch ab.
    Fehler → RuntimeError mit den letzten Zeilen der Ausgabe."""
    lauf.pruefen()
    protokoll.parent.mkdir(parents=True, exist_ok=True)
    with open(protokoll, "ab") as log:
        log.write(f"\n== {d.jetzt()} {' '.join(map(str, cmd))}\n".encode())
        log.flush()
        p = subprocess.Popen([str(c) for c in cmd], cwd=str(cwd), env=env, stdout=log, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True)
        with lauf._sperre:
            lauf._proc = p
        t0 = time.time()
        try:
            while p.poll() is None:
                if lauf.abgebrochen:
                    try:
                        os.killpg(p.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                    try:
                        p.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        try:
                            os.killpg(p.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        p.wait(timeout=10)
                    raise Abgebrochen("Abgebrochen")
                vergangen = time.time() - t0
                schaetz = min(0.95, vergangen / max(1.0, erwartet_s))
                lauf.melde(f"{text} ({int(vergangen)} s)", von + (bis - von) * schaetz)
                time.sleep(0.25)
        finally:
            with lauf._sperre:
                lauf._proc = None
    if lauf.abgebrochen:
        raise Abgebrochen("Abgebrochen")
    if p.returncode != 0:
        try:
            zeilen = protokoll.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-4:]
        except OSError:
            zeilen = []
        raise RuntimeError(f"{text.rstrip(' …')} ist fehlgeschlagen (Code {p.returncode}): " + " | ".join(zeilen)[-600:])
    lauf.melde(text, bis)


def _protokoll_pfad() -> Path:
    return pfade.werkstatt() / "logs" / "stimmen.log"


# ---------------------------------------------------------------------------------------------- Seed-VC / Qwen / deep-filter
def seedvc_lauf(quelle, referenz, ziel, diffusion_steps: int = 25, cfg_rate: float = 0.7, lauf: Lauf | None = None,
                von: float = 0.0, bis: float = 1.0) -> Path:
    """Seed-VC (V1, 22 kHz, ohne Tonhöhen-Modell) als Unterprozess: ``quelle`` klingt danach wie ``referenz``.
    Ohne GPU-Sperre – die holt der Aufrufer (``umwandeln`` bzw. ``sprechen``)."""
    lauf = lauf or Lauf()
    w = _brauche("seedvc")
    sv = Path(w["seedvc"])
    ziel = Path(ziel)
    steps = int(max(1, min(200, int(diffusion_steps))))
    cfg = float(max(0.0, min(1.0, float(cfg_rate))))
    with tempfile.TemporaryDirectory(prefix="knetomati_vc_") as tmp:
        tmp = Path(tmp)
        src, ref = tmp / "quelle.wav", tmp / "ziel.wav"
        _als_wav(quelle, src, rate=22050)
        _als_wav(referenz, ref, rate=22050)
        laenge = _laenge(src)
        cmd = [_seedvc_python(w), "inference.py", "--source", src, "--target", ref, "--output", tmp / "aus",
               "--diffusion-steps", steps, "--inference-cfg-rate", f"{cfg:.3f}"]
        env = _env_kind(w, {"HF_HOME": str(sv / "modelle" / "hf")})
        _prozess(lauf, cmd, sv, env, 15 + laenge * steps * 0.06, von, bis, "🎭 Seed-VC wandelt um …", _protokoll_pfad())
        fertig = sorted((tmp / "aus").glob("*.wav"))
        if not fertig:
            raise RuntimeError("Seed-VC hat keine Datei geschrieben (siehe logs/stimmen.log).")
        ziel.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fertig[-1], ziel)
    return ziel


def qwen_lauf(auftraege: list[dict], lauf: Lauf | None = None, von: float = 0.0, bis: float = 1.0,
              seed: int | None = None) -> list[Path]:
    """Qwen3-TTS VoiceDesign als Unterprozess. ``auftraege`` = [{text, instruct, sprache (de|en), ziel}].
    Ohne GPU-Sperre – die holt der Aufrufer."""
    lauf = lauf or Lauf()
    w = _brauche("qwentts")
    with tempfile.TemporaryDirectory(prefix="knetomati_tts_") as tmp:
        job = Path(tmp) / "auftrag.json"
        liste_ = [{"text": str(a["text"]), "instruct": str(a.get("instruct") or ""),
                   "sprache": QWEN_SPRACHE.get(str(a.get("sprache") or "de"), "German"), "ziel": str(a["ziel"])}
                  for a in auftraege]
        d.json_schreiben(job, {"modell": w["qwen_modell"], "auftraege": liste_, "seed": seed})
        zeichen = sum(len(a["text"]) for a in liste_)
        _prozess(lauf, [_qwen_python(w), _qwen_skript(), job], Path(w["qwentts"]), _env_kind(w),
                 20 + zeichen * 0.25, von, bis, "🤖 Qwen3-TTS spricht …", _protokoll_pfad())
    out = [Path(a["ziel"]) for a in liste_]
    fehlt = [p.name for p in out if not p.is_file()]
    if fehlt:
        raise RuntimeError("Qwen3-TTS hat nicht alle Dateien geschrieben: " + ", ".join(fehlt))
    return out


def deep_filter_bereit() -> bool:
    return werkzeug_status()["deep_filter"]["ok"]


def entrauschen(quelle, ziel) -> Path:
    """Entrauschen mit deep-filter (DeepFilterNet, CPU, nur für Sprache: Dauertöne werden mit entfernt).
    Eingang wird nach 48 kHz mono float gewandelt (24 bit liest deep-filter nicht). Ziel: WAV."""
    from core.dienste import ton
    w = _brauche("deep_filter")
    ziel = Path(ziel)
    with tempfile.TemporaryDirectory(prefix="knetomati_df_") as tmp:
        tmp = Path(tmp)
        ein = tmp / "ein.wav"
        ton._ff_ok("-loglevel", "error", "-y", "-i", quelle, "-ac", 1, "-ar", 48000, "-c:a", "pcm_f32le", ein)
        r = subprocess.run([w["deep_filter"], "-D", "-o", str(tmp / "aus"), str(ein)], capture_output=True, timeout=600,
                           stdin=subprocess.DEVNULL)
        aus = tmp / "aus" / "ein.wav"
        if r.returncode != 0 or not aus.is_file():
            fehler = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-2:]
            raise RuntimeError("deep-filter: " + " | ".join(fehler))
        ziel.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(aus, ziel)
    return ziel


def _als_wav(quelle, ziel, rate: int = 22050) -> Path:
    from core.dienste import ton
    ton._ff_ok("-loglevel", "error", "-y", "-i", quelle, "-vn", "-ac", 1, "-ar", rate, "-c:a", "pcm_s16le", ziel)
    return Path(ziel)


def _laenge(datei) -> float:
    from core.dienste import ton
    try:
        return float(ton.info(datei)["laenge_s"])
    except Exception:  # noqa: BLE001
        return 0.0


def tonhoehe_verschieben(quelle, ziel, halbtoene: float) -> Path:
    """Tonhöhe in Halbtönen ändern, Klangfarbe (Formanten) bleibt (ffmpeg rubberband)."""
    from core.dienste import ton
    f = 2 ** (float(halbtoene) / 12)
    ton._ff_ok("-loglevel", "error", "-y", "-i", quelle, "-af", f"rubberband=pitch={f:.5f}:formant=preserved",
               "-c:a", "pcm_s24le", ziel)
    return Path(ziel)


# ---------------------------------------------------------------------------------------------- Zielstimmen: Ablage
def _wurzel(projekt: str | None, ort: str) -> Path:
    if ort == "global" or not projekt:
        return pfade.daten() / "stimmen"
    from core.dienste import ton
    return ton.wurzel(projekt) / "stimmen"


def _ref(sid: str, ort: str) -> str:
    return (GLOBAL + sid) if ort == "global" else sid


def _dir_finden(projekt: str | None, sid: str) -> tuple[Path, str]:
    sid = str(sid or "").strip()
    if not sid:
        raise FileNotFoundError("Keine Zielstimme angegeben")
    if sid.startswith(GLOBAL):
        p = _wurzel(None, "global") / sid[len(GLOBAL):]
        if (p / "stimme.json").is_file():
            return p, "global"
        raise FileNotFoundError(f"Zielstimme nicht gefunden: {sid}")
    if projekt:
        p = _wurzel(projekt, "projekt") / sid
        if (p / "stimme.json").is_file():
            return p, "projekt"
    p = _wurzel(None, "global") / sid
    if (p / "stimme.json").is_file():
        return p, "global"
    raise FileNotFoundError(f"Zielstimme nicht gefunden: {sid}")


def _anreichern(st: dict, sd: Path, ort: str) -> dict:
    st = dict(st)
    st["ort"] = ort
    st["ref"] = _ref(st.get("id", sd.name), ort)
    st["referenz_pfad"] = str(sd / (st.get("referenz") or "referenz.wav"))
    ok, grund = verwendbar(st)
    st["verwendbar"], st["grund"] = ok, grund
    return st


def stimme_lade(projekt: str | None, sid: str) -> dict:
    """Zielstimme laden (``<id>`` im Projekt, sonst global; ``global:<id>`` nur global) – mit ``verwendbar``/``grund``."""
    sd, ort = _dir_finden(projekt, sid)
    return _anreichern(d.json_lesen(sd / "stimme.json", {}) or {}, sd, ort)


def stimmen_liste(projekt: str | None = None, mit_global: bool = True) -> list[dict]:
    """Alle Zielstimmen (Projekt zuerst, dann global). Nur aus der Werkstatt – nie aus seedvc/examples."""
    out = []
    orte = ([("projekt", _wurzel(projekt, "projekt"))] if projekt else []) + ([("global", _wurzel(None, "global"))]
                                                                            if mit_global else [])
    for ort, w in orte:
        if not w.is_dir():
            continue
        for sd in sorted(w.iterdir()):
            if (sd / "stimme.json").is_file():
                st = d.json_lesen(sd / "stimme.json", {}) or {}
                out.append(_anreichern(st, sd, ort))
    return out


def einwilligung_ok(e) -> bool:
    """Einwilligung einer Person: {person, datum, zweck, erteilt: true}, nicht widerrufen."""
    return (isinstance(e, dict) and e.get("erteilt") is True and not e.get("widerrufen")
            and all(str(e.get(k) or "").strip() for k in ("person", "datum", "zweck")))


def verwendbar(st: dict) -> tuple[bool, str]:
    """Darf die Stimme benutzt werden? (ok, Grund in Alltagssprache)."""
    art = st.get("art")
    if art == "synthetisch":
        if st.get("kennzeichen") != "synthetisch":
            return False, "Synthetische Stimme ohne Kennzeichen"
        ok, grund = True, "synthetisch (erfunden, keine echte Person)"
    elif art == "person":
        e = st.get("einwilligung") or {}
        if e.get("widerrufen"):
            return False, f"Einwilligung widerrufen ({e.get('widerrufen')})"
        if not einwilligung_ok(e):
            return False, "Einwilligung fehlt (wer, wann, wofür) – ohne Einwilligung nicht verwendbar"
        ok, grund = True, f"Einwilligung von {e['person']} ({e['datum']}): {e['zweck']}"
    else:
        return False, "Unbekannte Art"
    sha = st.get("referenz_sha256")
    if sha and sha in _beispiel_hashes():
        return False, "Beispielstimme aus Seed-VC (echte fremde Person) – nicht erlaubt"
    return ok, grund


_BEISPIELE: dict[str, set] = {}


def _beispiel_dir() -> Path:
    return Path(werkzeuge()["seedvc"]) / "examples"


def _beispiel_hashes() -> set:
    """SHA-256 aller Dateien in seedvc/examples (echte fremde Stimmen) – zum Ablehnen, nie zum Anbieten."""
    b = _beispiel_dir()
    key = str(b)
    if key not in _BEISPIELE:
        s = set()
        if b.is_dir():
            for p in b.rglob("*"):
                if p.is_file() and p.stat().st_size < 50_000_000:
                    try:
                        s.add(d.sha256_datei(p))
                    except OSError:
                        pass
        _BEISPIELE[key] = s
    return _BEISPIELE[key]


def _quelle_pruefen(datei: Path) -> None:
    p = Path(datei).resolve()
    b = _beispiel_dir().resolve()
    if p == b or b in p.parents or "seedvc/examples" in p.as_posix() or "seed-vc/examples" in p.as_posix():
        raise NichtErlaubt("Die Beispielstimmen von Seed-VC sind echte fremde Personen und dürfen nicht verwendet werden.")
    if p.is_file() and d.sha256_datei(p) in _beispiel_hashes():
        raise NichtErlaubt("Diese Datei ist eine Beispielstimme von Seed-VC (echte fremde Person) – nicht erlaubt.")


def _neues_dir(projekt: str | None, name: str, ort: str) -> tuple[Path, str]:
    if ort not in ("projekt", "global"):
        raise ValueError("ort muss „projekt“ oder „global“ sein")
    if ort == "projekt" and not projekt:
        raise ValueError("Für eine Projektstimme braucht es ein Projekt")
    w = _wurzel(projekt, ort)
    sid = d.eindeutig(d.slug(name), lambda k: (w / k).exists())
    sd = w / sid
    sd.mkdir(parents=True)
    return sd, sid


def _referenz_schreiben(quelle, ziel: Path) -> tuple[float, bool]:
    """Referenz → 48 kHz mono 24 bit, höchstens 30 s. Rückgabe (Länge, gekürzt)."""
    from core.dienste import ton
    lg = _laenge(quelle)
    if lg < REF_MIN_S:
        raise ValueError(f"Die Referenz ist {lg:.1f} s lang – sie muss mindestens {REF_MIN_S:g} s haben.".replace(".", ","))
    gekuerzt = lg > REF_MAX_S
    ton._ff_ok("-loglevel", "error", "-y", "-i", quelle, "-vn", "-t", f"{REF_MAX_S:.2f}", "-ac", 1, "-ar", ton.MASTER_RATE,
               "-c:a", ton.MASTER_CODEC, ziel)
    return min(lg, REF_MAX_S), gekuerzt


def einwilligung_normal(e: dict | None) -> dict:
    e = dict(e or {})
    out = {"person": str(e.get("person") or "").strip(), "datum": str(e.get("datum") or "").strip(),
           "zweck": str(e.get("zweck") or "").strip(), "erteilt": e.get("erteilt") is True}
    for k in ("nachweis", "widerrufen", "kontakt_vermerk"):
        if str(e.get(k) or "").strip():
            out[k] = str(e[k]).strip()
    return out


def stimme_aus_datei(projekt: str | None, datei, name: str, einwilligung: dict, ort: str = "projekt",
                     beschreibung: str = "", sprache: str = "de") -> dict:
    """Zielstimme aus der Aufnahme einer Person (5–30 s, längere werden auf 30 s gekürzt). Die Einwilligung
    (person, datum, zweck, erteilt=true) ist Pflicht – ohne sie wird nichts gespeichert."""
    datei = Path(datei)
    if not datei.is_file():
        raise FileNotFoundError(f"Datei nicht gefunden: {datei.name}")
    _quelle_pruefen(datei)
    e = einwilligung_normal(einwilligung)
    if not einwilligung_ok(e):
        raise NichtErlaubt("Ohne Einwilligung (wer, wann, wofür und das Häkchen „eingewilligt“) wird keine Stimme "
                           "einer Person gespeichert.")
    if not str(name or "").strip():
        raise ValueError("Die Stimme braucht einen Namen")
    sd, sid = _neues_dir(projekt, name, ort)
    try:
        lg, gek = _referenz_schreiben(datei, sd / "referenz.wav")
    except Exception:
        shutil.rmtree(sd, ignore_errors=True)
        raise
    st = {"id": sid, "name": name.strip(), "art": "person", "erstellt": d.jetzt(), "beschreibung": beschreibung.strip(),
          "sprache": sprache, "referenz": "referenz.wav", "referenz_laenge_s": round(lg, 2), "gekuerzt": gek,
          "referenz_sha256": d.sha256_datei(sd / "referenz.wav"), "quelle_datei": datei.name, "einwilligung": e}
    d.json_schreiben(sd / "stimme.json", st)
    return stimme_lade(projekt, _ref(sid, ort))


def stimme_synthetisch(projekt: str | None, name: str, beschreibung: str, probetext: str = "", ort: str = "projekt",
                       sprache: str = "de", lauf: Lauf | None = None, seed: int | None = None) -> dict:
    """Synthetische Zielstimme: Qwen3-TTS VoiceDesign erfindet die Stimme aus ``beschreibung`` (z. B. „rauer älterer
    Hafenarbeiter, tiefe Stimme“) und spricht einmal ``probetext``. Das Ergebnis wird als Referenz gespeichert."""
    beschreibung = str(beschreibung or "").strip()
    if not beschreibung:
        raise ValueError("Beschreib die Stimme (z. B. „rauer älterer Hafenarbeiter, tiefe Stimme“).")
    if not str(name or "").strip():
        raise ValueError("Die Stimme braucht einen Namen")
    _brauche("qwentts")
    lauf = lauf or Lauf()
    text = str(probetext or "").strip() or PROBETEXT.get(sprache, PROBETEXT["de"])
    seed = int(seed if seed is not None else int.from_bytes(os.urandom(2), "big"))
    _einzeln(lauf)
    try:
        with tempfile.TemporaryDirectory(prefix="knetomati_stimme_") as tmp:
            roh = Path(tmp) / "referenz_roh.wav"
            with GpuSperre("Qwen3-TTS Stimme", lauf):
                qwen_lauf([{"text": text, "instruct": beschreibung, "sprache": sprache, "ziel": roh}], lauf, 0.05, 0.95,
                          seed=seed)
            lauf.pruefen()
            sd, sid = _neues_dir(projekt, name, ort)
            try:
                lg, gek = _referenz_schreiben(roh, sd / "referenz.wav")
            except ValueError as e:
                shutil.rmtree(sd, ignore_errors=True)
                raise ValueError(f"{e} Bitte einen längeren Probetext nehmen.") from e
    finally:
        _einzeln_ende(lauf)
    st = {"id": sid, "name": name.strip(), "art": "synthetisch", "kennzeichen": "synthetisch", "erstellt": d.jetzt(),
          "beschreibung": beschreibung, "sprache": sprache, "referenz": "referenz.wav", "referenz_laenge_s": round(lg, 2),
          "gekuerzt": gek, "referenz_sha256": d.sha256_datei(sd / "referenz.wav"),
          "herkunft": {"werkzeug": "Qwen3-TTS VoiceDesign", "modell": Path(werkzeuge()["qwen_modell"]).name,
                       "lizenz": QWEN_LIZENZ, "instruct": beschreibung, "text": text, "seed": seed}}
    d.json_schreiben(sd / "stimme.json", st)
    lauf.melde("✓ Stimme erfunden", 1.0)
    return stimme_lade(projekt, _ref(sid, ort))


def einwilligung_setzen(projekt: str | None, sid: str, einwilligung: dict) -> dict:
    """Einwilligung einer Personenstimme ändern oder widerrufen (``widerrufen``: Datum/Text)."""
    sd, ort = _dir_finden(projekt, sid)
    st = d.json_lesen(sd / "stimme.json", {}) or {}
    if st.get("art") != "person":
        raise ValueError("Nur Stimmen von Personen haben eine Einwilligung")
    st["einwilligung"] = einwilligung_normal(einwilligung)
    d.json_schreiben(sd / "stimme.json", st)
    return _anreichern(st, sd, ort)


def stimme_aendern(projekt: str | None, sid: str, **felder) -> dict:
    """Name bzw. Beschreibung ändern (bei synthetischen Stimmen gilt die Beschreibung auch fürs Sprechenlassen)."""
    sd, ort = _dir_finden(projekt, sid)
    st = d.json_lesen(sd / "stimme.json", {}) or {}
    for k in ("name", "beschreibung", "sprache"):
        if k in felder and str(felder[k] or "").strip():
            st[k] = str(felder[k]).strip()
    d.json_schreiben(sd / "stimme.json", st)
    return _anreichern(st, sd, ort)


def stimme_loeschen(projekt: str | None, sid: str) -> None:
    """Zielstimme samt Referenz löschen (Stimmdaten einer Person: wirklich weg, kein Papierkorb)."""
    sd, _ort = _dir_finden(projekt, sid)
    shutil.rmtree(sd)


def herkunft_block(st: dict) -> dict:
    """Was im Manifest einer umgewandelten bzw. gesprochenen Version über die Zielstimme steht."""
    out = {"ref": st.get("ref"), "id": st.get("id"), "name": st.get("name"), "art": st.get("art"), "ort": st.get("ort"),
           "referenz_sha256": st.get("referenz_sha256")}
    if st.get("art") == "synthetisch":
        out["kennzeichen"] = "synthetisch"
        out["herkunft"] = st.get("herkunft")
    else:
        out["einwilligung"] = st.get("einwilligung")
    return out


def zielstimme_pruefen(projekt: str | None, block: dict) -> tuple[bool, str]:
    """Prüfpunkt für Versionen mit Zielstimme: gilt die Einwilligung noch? Synthetische Stimmen bleiben auch nach dem
    Löschen erlaubt (keine Person); bei Personen zählt der aktuelle Stand (Widerruf, Löschen)."""
    if not isinstance(block, dict) or not block:
        return True, ""
    if block.get("art") == "synthetisch":
        return True, f"Zielstimme „{block.get('name')}“ – synthetisch (keine echte Person)"
    try:
        st = stimme_lade(projekt, block.get("ref") or block.get("id") or "")
    except FileNotFoundError:
        return False, f"Zielstimme „{block.get('name')}“ gibt es nicht mehr – Einwilligung nicht mehr belegt"
    ok, grund = verwendbar(st)
    return ok, f"Zielstimme „{st.get('name')}“: {grund}"


# ---------------------------------------------------------------------------------------------- Umwandeln / Sprechen
def regler_normal(werte: dict | None) -> dict:
    out = {}
    for k, (_t, lo, hi, std, _s, _e, _x) in UMWANDLUNG_REGLER.items():
        v = (werte or {}).get(k, std)
        try:
            v = float(v)
        except (TypeError, ValueError):
            v = std
        v = min(hi, max(lo, v))
        out[k] = int(round(v)) if k in ("diffusion_steps", "tonhoehe_hs") else round(v, 3)
    return out


def _verwendbar_oder_fehler(projekt: str | None, sid: str) -> dict:
    st = stimme_lade(projekt, sid)
    if not st["verwendbar"]:
        raise NichtErlaubt(f"Zielstimme „{st.get('name')}“ ist nicht verwendbar: {st['grund']}")
    if not Path(st["referenz_pfad"]).is_file():
        raise FileNotFoundError(f"Referenz der Zielstimme „{st.get('name')}“ fehlt")
    return st


def umwandeln(projekt: str, tid: str, stimme: str, version: int | None = None, diffusion_steps: int = 25,
              cfg_rate: float = 0.7, tonhoehe_hs: float = 0, lauf: Lauf | None = None) -> dict:
    """Version eines Ton-Objekts (Standard: neueste) mit Seed-VC auf die Zielstimme umwandeln → **neue Version**
    (Herkunft „umwandlung“, ``basis`` = umgewandelte Version). Das Original bleibt erhalten (A/B im Detail).

    Prüft vorher die Einwilligung der Zielstimme und wartet auf eine freie GPU. Rückgabe wie ``ton.neue_version``."""
    from core.dienste import ton
    lauf = lauf or Lauf()
    st = _verwendbar_oder_fehler(projekt, stimme)
    _brauche("seedvc")
    vd = ton.version_pfad(projekt, tid, version)
    n_basis = int(vd.name[1:])
    ton.lade(projekt, tid)                          # gibt es das Ton-Objekt?
    r = regler_normal({"diffusion_steps": diffusion_steps, "cfg_rate": cfg_rate, "tonhoehe_hs": tonhoehe_hs})
    t0 = time.time()
    _einzeln(lauf)
    try:
        with tempfile.TemporaryDirectory(prefix="knetomati_umw_") as tmp:
            tmp = Path(tmp)
            aus = tmp / "umgewandelt.wav"
            lauf.melde("Prüft die GPU …", 0.0)
            with GpuSperre("Seed-VC", lauf):
                seedvc_lauf(vd / "ton.wav", st["referenz_pfad"], aus, r["diffusion_steps"], r["cfg_rate"], lauf, 0.02, 0.9)
            lauf.pruefen()
            if r["tonhoehe_hs"]:
                lauf.melde("Tonhöhe anpassen …", 0.92)
                aus = tonhoehe_verschieben(aus, tmp / "tonhoehe.wav", r["tonhoehe_hs"])
            lauf.melde("Speichert die neue Version …", 0.95)
            ton.speichern(projekt, tid, zielstimme=st["ref"])
            info = {"werkzeug": "Seed-VC", "lizenz": SEEDVC_LIZENZ, "modus": "V1 22 kHz ohne Tonhöhen-Modell",
                    "parameter": r, "basis": n_basis, "dauer_s": round(time.time() - t0, 1),
                    "tonhoehe": "danach mit rubberband, Formanten erhalten" if r["tonhoehe_hs"] else None}
            erg = ton.neue_version(projekt, tid, aus, quelle_art="umwandlung", basis=n_basis,
                                   notiz=f"Umgewandelt auf „{st['name']}“ (aus v{n_basis})",
                                   eingaben=[f"versionen/v{n_basis}/ton.wav", f"zielstimme:{st['ref']}"],
                                   extra={"umwandlung": info, "stimme_herkunft": herkunft_block(st),
                                          "zielstimme": st["ref"]})
    finally:
        _einzeln_ende(lauf)
    lauf.melde(f"✓ v{erg['version']} umgewandelt", 1.0)
    return erg


def sprechen(projekt: str, stimme: str, text: str | None = None, tid: str | None = None, line_id: str | None = None,
             sprache: str | None = None, angleichen: bool = True, lauf: Lauf | None = None,
             seed: int | None = None) -> dict:
    """Text ohne Aufnahme sprechen lassen: Qwen3-TTS mit einer **synthetischen** Zielstimme (deren Beschreibung).
    ``angleichen`` wandelt das Ergebnis danach mit Seed-VC auf die gespeicherte Referenz um, damit alle Zeilen der
    Figur gleich klingen (fehlt Seed-VC, wird ohne Angleichen gespeichert).

    Ziel: ``tid`` (neue Version) oder ``line_id`` aus der Aufnahmeliste (legt das Ton-Objekt bei Bedarf an) oder
    nur ``text`` (neues Ton-Objekt). Die Version bekommt die Herkunft „tts“."""
    from core.dienste import ton
    lauf = lauf or Lauf()
    st = _verwendbar_oder_fehler(projekt, stimme)
    if st.get("art") != "synthetisch":
        raise NichtErlaubt("Sprechen lassen geht nur mit einer synthetischen Stimme (keine echte Person).")
    _brauche("qwentts")
    zeile = None
    if line_id:
        zeile = next((z for z in ton.zeilen(projekt) if z.get("line_id") == line_id
                      and (not sprache or (z.get("sprache") or "de") == sprache)), None)
        if zeile is None:
            raise FileNotFoundError(f"Zeile nicht gefunden: {line_id}")
        text = text or zeile.get("text")
        tid = tid or zeile.get("ton") or None
        sprache = sprache or zeile.get("sprache")
    if tid and not text:
        t = ton.lade(projekt, tid)
        text = t.get("text") or ""
        sprache = sprache or t.get("sprache")
    text = str(text or "").strip()
    if not text:
        raise ValueError("Kein Text zum Sprechen")
    sprache = sprache or "de"
    seed = int(seed if seed is not None else (st.get("herkunft") or {}).get("seed") or 1)
    mit_vc = bool(angleichen) and werkzeug_status()["seedvc"]["ok"]
    t0 = time.time()
    _einzeln(lauf)
    try:
        with tempfile.TemporaryDirectory(prefix="knetomati_tts_") as tmp:
            tmp = Path(tmp)
            roh = tmp / "tts.wav"
            lauf.melde("Prüft die GPU …", 0.0)
            with GpuSperre("Qwen3-TTS", lauf):
                qwen_lauf([{"text": text, "instruct": st.get("beschreibung", ""), "sprache": sprache, "ziel": roh}], lauf,
                          0.02, 0.55 if mit_vc else 0.9, seed=seed)
                aus = roh
                if mit_vc:
                    aus = seedvc_lauf(roh, st["referenz_pfad"], tmp / "angeglichen.wav", 25, 0.7, lauf, 0.55, 0.9)
            lauf.pruefen()
            lauf.melde("Speichert …", 0.93)
            info = {"werkzeug": "Qwen3-TTS VoiceDesign", "lizenz": QWEN_LIZENZ, "text": text, "sprache": sprache,
                    "instruct": st.get("beschreibung", ""), "seed": seed, "angeglichen": mit_vc,
                    "angleichen_werkzeug": ("Seed-VC", SEEDVC_LIZENZ) if mit_vc else None,
                    "dauer_s": round(time.time() - t0, 1)}
            erg = _tts_speichern(projekt, st, text, sprache, zeile, tid, aus, tmp / "getrimmt.wav", info)
            tid = erg["ton"]
    finally:
        _einzeln_ende(lauf)
    lauf.melde(f"✓ v{erg['version']} gesprochen", 1.0)
    return erg


def _tts_speichern(projekt: str, st: dict, text: str, sprache: str, zeile: dict | None, tid: str | None, aus: Path,
                   getrimmt: Path, info: dict) -> dict:
    """Gesprochene Datei als Version speichern (legt das Ton-Objekt der Zeile bei Bedarf an). Rückgabe {ton, …}."""
    from core.dienste import ton
    aus = _stille_trimmen(aus, getrimmt)
    if not tid:
        felder = {"text": text, "sprache": sprache, "zielstimme": st["ref"], "quelle_art": "tts"}
        if zeile:
            felder.update({k: zeile[k] for k in ("line_id", "rolle", "untertitel", "klasse") if zeile.get(k)})
        kurz_ = text if len(text) <= 40 else text[:38].rstrip() + " …"
        name = f"{zeile['rolle']}: {kurz_}" if zeile and zeile.get("rolle") else kurz_
        tneu = ton.anlegen(projekt, name, "stimme", bereich=(zeile or {}).get("bereich") or "stimmen",
                           id=ton.zeilen_ton_id(zeile), **felder)
        tid = tneu["id"]
        if zeile:
            ton.zeile_ton_setzen(projekt, zeile["line_id"], tid, zeile.get("sprache") or None)
    else:
        ton.speichern(projekt, tid, zielstimme=st["ref"])
    erg = ton.neue_version(projekt, tid, aus, quelle_art="tts",
                           notiz=f"Gesprochen von „{st['name']}“ (Qwen3-TTS{', angeglichen' if info.get('angeglichen') else ''})",
                           eingaben=[f"text:{text}", f"zielstimme:{st['ref']}"],
                           extra={"tts": info, "stimme_herkunft": herkunft_block(st), "zielstimme": st["ref"]})
    return {"ton": tid, **erg}


def stapel_zeilen(projekt: str, rolle: str | None = None, line_ids: list[str] | None = None,
                  sprache: str | None = None, nur_ohne_ton: bool = False) -> list[dict]:
    """Zeilen für das Sprechen im Stapel: alle einer Rolle bzw. die genannten line_ids (optional nur eine Sprache,
    optional nur Zeilen ohne Ton)."""
    from core.dienste import ton
    ids = set(line_ids or [])
    out = []
    for z in ton.zeilen(projekt):
        if rolle and (z.get("rolle") or "") != rolle:
            continue
        if ids and z.get("line_id") not in ids:
            continue
        if sprache and (z.get("sprache") or "de") != sprache:
            continue
        if nur_ohne_ton and z.get("ton"):
            continue
        if str(z.get("text") or "").strip():
            out.append(z)
    return out


def sprechen_stapel(projekt: str, stimme: str, rolle: str | None = None, line_ids: list[str] | None = None,
                    sprache: str | None = None, nur_ohne_ton: bool = False, angleichen: bool = True,
                    lauf: Lauf | None = None, seed: int | None = None) -> dict:
    """„Alle Zeilen einer Figur sprechen“: Qwen3-TTS lädt das Modell **einmal** und spricht alle Zeilen in einem
    Prozess; danach gleicht Seed-VC jede Zeile an die Referenz an (je Zeile ein kurzer Lauf). Die GPU-Sperre gilt für
    den ganzen Stapel. Jede Zeile bekommt eine neue Version (bzw. ein neues Ton-Objekt) mit Herkunft „tts“.

    Rückgabe {gesprochen: [{line_id, sprache, ton, version}], fehler: [{line_id, text}], dauer_s}."""
    lauf = lauf or Lauf()
    st = _verwendbar_oder_fehler(projekt, stimme)
    if st.get("art") != "synthetisch":
        raise NichtErlaubt("Sprechen lassen geht nur mit einer synthetischen Stimme (keine echte Person).")
    _brauche("qwentts")
    if not rolle and not line_ids:
        raise ValueError("Welche Zeilen? Rolle oder line_ids angeben.")
    zs = stapel_zeilen(projekt, rolle, line_ids, sprache, nur_ohne_ton)
    if not zs:
        raise ValueError("Keine passenden Zeilen gefunden" + (f" für „{rolle}“" if rolle else "") + ".")
    seed = int(seed if seed is not None else (st.get("herkunft") or {}).get("seed") or 1)
    mit_vc = bool(angleichen) and werkzeug_status()["seedvc"]["ok"]
    t0 = time.time()
    gesprochen, fehler = [], []
    _einzeln(lauf)
    try:
        with tempfile.TemporaryDirectory(prefix="knetomati_stapel_") as tmp:
            tmp = Path(tmp)
            auftraege = [{"text": z["text"], "instruct": st.get("beschreibung", ""), "sprache": z.get("sprache") or "de",
                          "ziel": tmp / f"tts_{i:03d}.wav"} for i, z in enumerate(zs)]
            lauf.melde("Prüft die GPU …", 0.0)
            with GpuSperre("Qwen3-TTS Stapel", lauf):
                qwen_lauf(auftraege, lauf, 0.02, 0.5 if mit_vc else 0.9, seed=seed)
                fertig_ = []
                for i, (z, a) in enumerate(zip(zs, auftraege)):
                    lauf.pruefen()
                    aus = Path(a["ziel"])
                    if mit_vc:
                        von = 0.5 + 0.4 * i / len(zs)
                        try:
                            aus = seedvc_lauf(aus, st["referenz_pfad"], tmp / f"vc_{i:03d}.wav", 25, 0.7, lauf, von,
                                              von + 0.4 / len(zs))
                        except Abgebrochen:
                            raise
                        except Exception as e:  # noqa: BLE001 – eine Zeile darf den Stapel nicht kippen
                            fehler.append({"line_id": z.get("line_id"), "text": f"Angleichen: {str(e)[:200]}"})
                            continue
                    fertig_.append((z, aus))
            lauf.pruefen()
            for i, (z, aus) in enumerate(fertig_):
                lauf.melde(f"Speichert Zeile {i + 1}/{len(fertig_)} …", 0.9 + 0.09 * i / max(1, len(fertig_)))
                info = {"werkzeug": "Qwen3-TTS VoiceDesign", "lizenz": QWEN_LIZENZ, "text": z["text"],
                        "sprache": z.get("sprache") or "de", "instruct": st.get("beschreibung", ""), "seed": seed,
                        "angeglichen": mit_vc, "angleichen_werkzeug": ("Seed-VC", SEEDVC_LIZENZ) if mit_vc else None,
                        "stapel": len(zs), "dauer_s": round(time.time() - t0, 1)}
                try:
                    erg = _tts_speichern(projekt, st, z["text"], z.get("sprache") or "de", z, z.get("ton") or None, aus,
                                         tmp / f"getrimmt_{i:03d}.wav", info)
                except Exception as e:  # noqa: BLE001
                    fehler.append({"line_id": z.get("line_id"), "text": str(e)[:200]})
                    continue
                gesprochen.append({"line_id": z.get("line_id"), "sprache": z.get("sprache") or "de", "ton": erg["ton"],
                                   "version": erg["version"]})
    finally:
        _einzeln_ende(lauf)
    lauf.melde(f"✓ {len(gesprochen)} Zeilen gesprochen", 1.0)
    return {"gesprochen": gesprochen, "fehler": fehler, "dauer_s": round(time.time() - t0, 1), "angeglichen": mit_vc}


def _stille_trimmen(quelle, ziel) -> Path:
    from core.dienste import ton
    try:
        ton._ff_ok("-loglevel", "error", "-y", "-i", quelle, "-af",
                   "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.08,areverse,"
                   "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.15,areverse",
                   "-c:a", "pcm_s24le", ziel)
        if _laenge(ziel) > 0.2:
            return Path(ziel)
    except RuntimeError:
        pass
    return Path(quelle)


def kurz(st: dict) -> dict:
    """Stimme für Listen (MCP, Oberfläche) ohne lange Felder."""
    out = {k: st.get(k) for k in ("ref", "id", "name", "art", "ort", "kennzeichen", "beschreibung", "sprache",
                                  "referenz_laenge_s", "verwendbar", "grund")}
    if st.get("art") == "person":
        e = st.get("einwilligung") or {}
        out["einwilligung"] = {k: e.get(k) for k in ("person", "datum", "zweck", "erteilt", "widerrufen") if k in e}
    return {k: v for k, v in out.items() if v not in (None, "")}

