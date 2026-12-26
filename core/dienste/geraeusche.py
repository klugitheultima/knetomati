"""Geräusche erzeugen (AU3): Stable Audio 3 Small SFX über ComfyUI – Text → kurzes Geräusch, mehrere Varianten.

Alles ohne Qt. Der Weg zur GPU ist **derselbe wie beim 3D-Kneten**: die ComfyUI-Steuerung ``core.motoren.comfyui.ComfyUI``.
- In der App läuft das Erzeugen als Auftrag der Warteschlange (Job-Art ``ton``) mit deren ComfyUI-Instanz – nacheinander
  mit dem Kneten, nie gleichzeitig. Die Warteschlange beendet ComfyUI wieder, wenn nichts mehr wartet.
- Ohne App (MCP) gilt: Läuft ComfyUI schon (Port 8188, z. B. die App knetet gerade), geht der Graph in **deren**
  Warteschlange. Läuft sie nicht, wird sie über denselben Weg wie in der App gestartet (gleiche venv, Ausgabeordner,
  Protokoll) und danach wieder beendet.
- GPU-Sperre ``/tmp/knetomati_gpu.lock``: Ist sie von jemand anderem gesetzt, wird gewartet. Während des Erzeugens hält
  Knet-O-MatI die Sperre selbst. Fremde Prozesse werden nie beendet; abgebrochen wird nur der eigene Graph.

Ergebnis: je Variante eine **Version** des Ton-Objekts mit ``variante`` (= ``{nr}`` im Lieferpfad), Herkunft
``quelle: "stable_audio_3_small_sfx"``, ``erzeugung`` (Prompt, Seed, Dauer, Schritte …) und dem Lizenzhinweis
(Stability AI Community License; Text-Encoder T5Gemma unter den Gemma-Nutzungsbedingungen). Gemessen wird wie immer
(kurze SFX: Spitze −6 bis −3 dBFS, True Peak ≤ −1 dBTP) – nichts wird automatisch angeglichen.

Der Prompt geht auf Englisch ans Modell. ``prompt_vorschlag`` übersetzt eine deutsche Beschreibung grob über eine
kleine Wortliste (Hilfe für Timo, im Dialog änderbar); die KI gibt über MCP gleich einen englischen Prompt mit.
"""
from __future__ import annotations

import json
import os
import random
import re
import tempfile
import time
import urllib.error
import uuid
from pathlib import Path

from core import pfade
from core.dienste import _datei as d

HERKUNFT = "stable_audio_3_small_sfx"
MODELL_DATEI = "stable_audio_3_small_sfx.safetensors"
TEXTENCODER_DATEI = "t5gemma_b_b_ul2.safetensors"
WORKFLOW_REL = "audio/workflows/sa3_small_sfx_api.json"     # in der Werkstatt (von SA1 abgelegt), sonst eingebaut
STANDARD = {"dauer_s": 3.0, "varianten": 3, "steps": 8}
DAUER_MIN, DAUER_MAX = 0.5, 20.0
VARIANTEN_MAX = 5
ENDUNGEN = (".flac", ".wav", ".ogg", ".mp3")
LIZENZ = {
    "art": "Stability AI Community License",
    "modell": "Stable Audio 3 Small SFX (Stability AI), ComfyUI-Repack",
    "textencoder": "T5Gemma (Google) – Gemma-Nutzungsbedingungen",
    "hinweis": ("KI-erzeugt. Kostenlos für Forschung, nicht-kommerzielle Nutzung und kommerziell bis 1 Mio. USD "
                "Jahresumsatz; für kommerzielle Nutzung ist eine Registrierung bei Stability AI nötig (darüber "
                "Enterprise-Lizenz). Für den Text-Encoder gelten die Gemma-Nutzungsbedingungen."),
    "url": "https://stability.ai/community-license-agreement",
}
WARTE_TAKT_S = 2.0
ZEIT_JE_VARIANTE_S = 60.0       # Obergrenze je Graph, sobald er rechnet (gemessen: < 20 s inkl. Laden)


class GeraeuschFehler(RuntimeError):
    """Erzeugen nicht möglich – der Text ist für Menschen gedacht."""


# ---------------------------------------------------------------------------------------------- Einrichtung
def comfy_port() -> int:
    try:
        return int(os.environ.get("KNETOMATI_COMFY_PORT") or 8188)
    except ValueError:
        return 8188


def _modell_orte() -> list[Path]:
    w = pfade.werkstatt()
    return [pfade.comfyui_dir() / "models", w / "modelle"]


def status() -> dict:
    """{ok, text, modell, textencoder, comfyui} – in Alltagssprache, ohne Absturz."""
    comfy_py = pfade.comfyui_dir() / ".venv" / "bin" / "python"
    modell = next((o / "checkpoints" / MODELL_DATEI for o in _modell_orte() if (o / "checkpoints" / MODELL_DATEI).is_file()), None)
    te = next((o / "text_encoders" / TEXTENCODER_DATEI for o in _modell_orte()
               if (o / "text_encoders" / TEXTENCODER_DATEI).is_file()), None)
    if not comfy_py.exists():
        return {"ok": False, "text": "ComfyUI ist nicht eingerichtet (KI-Motor fehlt in der Werkstatt).",
                "modell": bool(modell), "textencoder": bool(te), "comfyui": False}
    if modell is None or te is None:
        fehlt = [n for n, p in (("Stable Audio 3 Small SFX", modell), ("Text-Encoder T5Gemma", te)) if p is None]
        return {"ok": False, "text": "Für Geräusche fehlt: " + ", ".join(fehlt) + " (ComfyUI-Modellordner).",
                "modell": bool(modell), "textencoder": bool(te), "comfyui": True}
    return {"ok": True, "text": "bereit", "modell": True, "textencoder": True, "comfyui": True}


# ---------------------------------------------------------------------------------------------- Prompt (Deutsch → Englisch)
# Kleine Wortliste für einen ersten englischen Prompt. Unbekannte Wörter bleiben stehen; Timo kann alles ändern.
WOERTER = {
    "tür": "door", "türe": "door", "tor": "gate", "klappe": "hatch", "deckel": "lid", "fenster": "window",
    "stahltür": "steel door", "metalltür": "metal door", "holztür": "wooden door", "schiebetür": "sliding door",
    "rostig": "rusty", "rostige": "rusty", "rostiger": "rusty", "rostiges": "rusty", "rost": "rust",
    "metall": "metal", "metallisch": "metallic", "metallischer": "metallic", "metallisches": "metallic",
    "stahl": "steel", "eisen": "iron", "blech": "sheet metal", "holz": "wood", "hölzern": "wooden", "stein": "stone",
    "glas": "glass", "beton": "concrete", "kies": "gravel", "sand": "sand", "erde": "dirt", "gras": "grass",
    "wasser": "water", "schlamm": "mud", "plastik": "plastic", "kunststoff": "plastic", "kette": "chain",
    "ketten": "chains", "seil": "rope", "kabel": "cable", "rohr": "pipe", "dampf": "steam", "druckluft": "compressed air",
    "öffnet": "opening", "öffnen": "open", "schließt": "closing", "schließen": "close", "zu": "shut", "auf": "open",
    "knarzen": "creak", "knarzt": "creaking", "quietschen": "squeak", "quietscht": "squeaking", "knarren": "creak",
    "knall": "bang", "knallen": "bang", "schlag": "hit", "schlagen": "hit", "klopfen": "knock", "klopft": "knocking",
    "zuschlagen": "slam", "zuknallen": "slam", "knirschen": "crunch", "rasseln": "rattle", "rasselt": "rattling",
    "klappern": "clatter", "klirren": "clink", "scheppern": "clang", "zischen": "hiss", "zischt": "hissing",
    "summen": "hum", "brummen": "hum", "brummt": "humming", "surren": "whir", "piepen": "beep", "piept": "beeping",
    "rauschen": "noise", "pfeifen": "whistle", "heulen": "howl", "dröhnen": "drone", "rumpeln": "rumble",
    "poltern": "rumble", "kratzen": "scrape", "schleifen": "grind", "rollen": "rolling", "tropfen": "dripping",
    "plätschern": "splashing", "spritzen": "splash", "brechen": "break", "zerbrechen": "shatter", "splittern": "splinter",
    "schuss": "gunshot", "schüsse": "gunshots", "gewehr": "rifle", "pistole": "pistol", "explosion": "explosion",
    "detonation": "detonation", "einschlag": "impact", "aufprall": "impact", "treffer": "hit",
    "schritt": "footstep", "schritte": "footsteps", "laufen": "running", "gehen": "walking", "springen": "jump",
    "motor": "engine", "motoren": "engines", "maschine": "machine", "generator": "generator", "pumpe": "pump",
    "lüfter": "fan", "ventilator": "fan", "turbine": "turbine", "windrad": "wind turbine", "kran": "crane",
    "aufzug": "elevator", "förderband": "conveyor belt", "zug": "train", "bahn": "train", "lok": "locomotive",
    "auto": "car", "lkw": "truck", "laster": "truck", "bagger": "excavator", "hubschrauber": "helicopter",
    "flugzeug": "airplane", "schiff": "ship", "boot": "boat", "hupe": "horn", "sirene": "siren", "alarm": "alarm",
    "glocke": "bell", "funk": "radio", "funkgerät": "radio", "schalter": "switch", "knopf": "button", "hebel": "lever",
    "ventil": "valve", "relais": "relay", "strom": "electricity", "funken": "sparks", "elektrisch": "electric",
    "wind": "wind", "regen": "rain", "gewitter": "thunderstorm", "donner": "thunder", "feuer": "fire",
    "vogel": "bird", "vögel": "birds", "hund": "dog", "möwe": "seagull", "möwen": "seagulls", "meer": "sea",
    "welle": "wave", "wellen": "waves", "hafen": "harbor", "fabrik": "factory", "halle": "hall", "tunnel": "tunnel",
    "langsam": "slow", "schnell": "fast", "laut": "loud", "leise": "quiet", "kurz": "short", "kurzer": "short",
    "kurzes": "short", "lang": "long", "lange": "long", "langer": "long", "schwer": "heavy", "schwere": "heavy",
    "schwerer": "heavy", "leicht": "light", "groß": "large", "große": "large", "großer": "large", "klein": "small",
    "kleine": "small", "kleiner": "small", "alt": "old", "alte": "old", "alter": "old", "neu": "new", "kaputt": "broken",
    "tief": "deep", "tiefer": "deep", "hoch": "high", "hell": "bright", "dumpf": "muffled", "hart": "hard",
    "weich": "soft", "trocken": "dry", "nass": "wet", "nah": "close", "fern": "distant", "entfernt": "distant",
    "hall": "reverb", "nachhall": "reverb", "echo": "echo", "innen": "indoor", "draußen": "outdoor",
    "industriell": "industrial", "mechanisch": "mechanical", "digital": "digital", "futuristisch": "futuristic",
    "einmal": "single", "mehrmals": "repeated", "dauerton": "continuous", "schleife": "loop", "anlauf": "start-up",
    "auslauf": "wind-down", "anfahren": "starting", "bremsen": "braking", "leerlauf": "idle", "fahrt": "driving",
    "fällt": "falls", "fallen": "falling", "zufallen": "slam shut", "kippt": "tipping over", "rutscht": "sliding",
    "und": "and", "mit": "with", "ohne": "without", "von": "of", "im": "in", "in": "in", "am": "at", "an": "at",
}
_FUELL = {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einer", "eines", "einem", "einen", "sehr", "etwas",
          "bitte", "soll", "sollte", "klingen", "klingt", "wie", "so", "ca", "etwa", "circa", "sekunden", "sekunde", "s"}


def prompt_vorschlag(beschreibung: str) -> str:
    """Grobe Übersetzung Deutsch → Englisch über die Wortliste (Wort für Wort, Satzzeichen trennen Teile).
    Zahlen mit „s“/„Sekunden“ fallen weg (die Dauer ist ein eigenes Feld)."""
    teile = []
    for teil in re.split(r"[,;.\n]+", str(beschreibung or "")):
        woerter = []
        for w in re.findall(r"[\wäöüÄÖÜß-]+", teil):
            k = w.lower()
            if k in _FUELL or re.fullmatch(r"\d+([.,]\d+)?", k):
                continue
            woerter.append(WOERTER.get(k, w))
        if woerter:
            teile.append(" ".join(woerter))
    return ", ".join(teile)


# ---------------------------------------------------------------------------------------------- Graph
def _eingebauter_graph() -> dict:
    """Gleicher Graph wie werkstatt/audio/workflows/sa3_small_sfx_api.json (SA1, Blueprint „Medium“)."""
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": MODELL_DATEI}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": TEXTENCODER_DATEI, "type": "stable_audio", "device": "default"}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["2", 0]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["2", 0]}},
        "5": {"class_type": "EmptyLatentAudio", "inputs": {"seconds": 3.0, "batch_size": 1}},
        "6": {"class_type": "KSampler", "inputs": {"seed": 42, "steps": 8, "cfg": 1.0, "sampler_name": "lcm",
                                                    "scheduler": "simple", "denoise": 1.0, "model": ["1", 0],
                                                    "positive": ["3", 0], "negative": ["4", 0], "latent_image": ["5", 0]}},
        "7": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "SaveAudioAdvanced", "inputs": {"audio": ["7", 0], "filename_prefix": "audio/sa3_sfx", "format": "flac"}},
    }


def workflow() -> tuple[dict, str]:
    """(Graph, Herkunft) – die Datei aus der Werkstatt, wenn sie da und lesbar ist, sonst der eingebaute Graph."""
    p = pfade.werkstatt() / WORKFLOW_REL
    try:
        g = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(g, dict) and any(isinstance(v, dict) and v.get("class_type") == "KSampler" for v in g.values()):
            return g, "werkstatt:" + WORKFLOW_REL
    except (OSError, ValueError):
        pass
    return _eingebauter_graph(), "eingebaut"


def graph_bauen(prompt: str, dauer_s: float, seed: int, steps: int = 8, prefix: str = "audio/knetomati_sfx") -> dict:
    """Platzhalter füllen: positiver Prompt (KSampler.positive), Dauer (EmptyLatentAudio), Seed/Schritte (KSampler),
    Dateiname (SaveAudio…). Die Knoten werden über ihren Typ gefunden, nicht über feste Nummern."""
    g, _quelle = workflow()
    g = json.loads(json.dumps({k: v for k, v in g.items() if isinstance(v, dict) and "class_type" in v}))
    ks = next((v for v in g.values() if v["class_type"] == "KSampler"), None)
    if ks is None:
        raise GeraeuschFehler("Der Geräusch-Workflow ist unvollständig (KSampler fehlt).")
    ks["inputs"]["seed"] = int(seed)
    ks["inputs"]["steps"] = int(steps)
    pos = ks["inputs"].get("positive")
    if isinstance(pos, list) and str(pos[0]) in g:
        g[str(pos[0])]["inputs"]["text"] = str(prompt)
    for v in g.values():
        if v["class_type"] == "EmptyLatentAudio":
            v["inputs"]["seconds"] = float(dauer_s)
        elif v["class_type"].startswith("SaveAudio"):
            v["inputs"]["filename_prefix"] = prefix
    return g


# ---------------------------------------------------------------------------------------------- GPU-Sperre
def _gpu_fremde() -> list[dict]:
    from core.motoren import gpu
    try:
        return gpu.fremde_prozesse((), 2048)
    except Exception:  # noqa: BLE001
        return []


def _sperre_grund(comfy_laeuft: bool) -> str:
    """Leer, wenn wir loslegen dürfen. Läuft ComfyUI schon, zählt nur eine fremde Sperre (der Graph geht dann in deren
    Warteschlange); sonst auch fremde GPU-Prozesse über 2 GB."""
    from core.dienste import stimmen
    sp = stimmen.sperre_pfad()
    if sp.exists():
        try:
            info = json.loads(sp.read_text(encoding="utf-8") or "{}")
        except (OSError, ValueError):
            info = {}
        if stimmen._eigene_tote_sperre(info):
            try:
                sp.unlink()
            except OSError:
                pass
        else:
            wer = info.get("wer") or "unbekannt"
            return f"GPU-Sperre gesetzt von „{wer}“" + (f" seit {info['seit']}" if info.get("seit") else "")
    if not comfy_laeuft:
        fremd = _gpu_fremde()
        if fremd:
            return "GPU belegt durch " + ", ".join(f"{p['name'].rsplit('/', 1)[-1]} ({p['mb']} MB)" for p in fremd)
    return ""


class _Sperre:
    """Wartet (abbrechbar, höchstens ``lauf.max_warten_s``), bis die GPU frei ist, und hält dann die Sperre."""

    def __init__(self, lauf, comfy):
        self.lauf, self.comfy = lauf, comfy
        self._gesetzt = False

    def __enter__(self):
        from core.dienste import stimmen
        t0 = time.time()
        sp = stimmen.sperre_pfad()
        while True:
            self.lauf.pruefen()
            grund = _sperre_grund(self.comfy.laeuft())
            if not grund:
                try:
                    fd = os.open(sp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
                except FileExistsError:
                    grund = "GPU-Sperre wurde gerade von jemand anderem gesetzt"
                else:
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        json.dump({"wer": "Knet-O-MatI Geräusche", "seit": d.jetzt(), "pid": os.getpid()}, f)
                    self._gesetzt = True
                    return self
            mw = self.lauf.max_warten_s
            if mw is not None and time.time() - t0 >= mw:
                raise stimmen.GpuBelegt(f"Die GPU ist belegt: {grund}. Bitte später noch einmal versuchen.")
            self.lauf.melde(f"⏳ Wartet auf die GPU – {grund}", wartet=True)
            self.lauf._abbruch.wait(WARTE_TAKT_S)

    def __exit__(self, *_):
        if not self._gesetzt:
            return False
        from core.dienste import stimmen
        sp = stimmen.sperre_pfad()
        try:
            info = json.loads(sp.read_text(encoding="utf-8") or "{}")
            if info.get("pid") == os.getpid() and str(info.get("wer", "")).startswith("Knet-O-MatI Geräusche"):
                sp.unlink()
        except (OSError, ValueError):
            pass
        self._gesetzt = False
        return False


# ---------------------------------------------------------------------------------------------- Ein Graph über die API
def _in_warteschlange(comfy, pid: str) -> str:
    """„laeuft“, „wartet“ oder „“ (nicht mehr in ComfyUIs Warteschlange)."""
    try:
        q = comfy._get("/queue")
    except Exception:  # noqa: BLE001
        return ""
    for e in q.get("queue_running") or []:
        if len(e) > 1 and e[1] == pid:
            return "laeuft"
    for e in q.get("queue_pending") or []:
        if len(e) > 1 and e[1] == pid:
            return "wartet"
    return ""


def graph_ausfuehren(comfy, graph: dict, ziel: Path, lauf, von: float, bis: float, text: str) -> Path:
    """Schickt den Graphen in ComfyUIs Warteschlange und holt die Tondatei ab.

    Wartet geduldig, solange der Graph hinter fremder Arbeit ansteht (z. B. ein Knetlauf). Abbrechen nimmt ihn aus der
    Warteschlange bzw. unterbricht nur, wenn **unser** Graph gerade rechnet."""
    from core.motoren.comfyui import ComfyFehler
    try:
        pid = comfy._post("/prompt", json.dumps({"prompt": graph, "client_id": uuid.uuid4().hex}).encode())["prompt_id"]
    except urllib.error.HTTPError as e:
        raise ComfyFehler("ComfyUI lehnte den Geräusch-Graphen ab: " + e.read().decode(errors="replace")[:1500])
    t_rechnet = None
    while True:
        if lauf.abgebrochen:
            zustand = _in_warteschlange(comfy, pid)
            try:
                if zustand == "wartet":
                    comfy._post("/queue", json.dumps({"delete": [pid]}).encode())
                elif zustand == "laeuft":
                    comfy._post("/interrupt", b"{}")
            except Exception:  # noqa: BLE001
                pass
            lauf.pruefen()
        h = comfy._get(f"/history/{pid}")
        if pid in h:
            st = h[pid].get("status", {})
            if st.get("status_str") == "error" or st.get("completed"):
                break
        zustand = _in_warteschlange(comfy, pid)
        if zustand == "laeuft":
            t_rechnet = t_rechnet or time.time()
            dauer = time.time() - t_rechnet
            if dauer > ZEIT_JE_VARIANTE_S * 3:
                try:
                    comfy._post("/interrupt", b"{}")
                except Exception:  # noqa: BLE001
                    pass
                raise ComfyFehler(f"Geräusch-Graph rechnete länger als {int(ZEIT_JE_VARIANTE_S * 3)} s – abgebrochen")
            lauf.melde(f"{text} ({int(dauer)} s)", von + (bis - von) * min(0.9, dauer / 20.0))
        elif zustand == "wartet":
            lauf.melde(f"{text} – wartet in der ComfyUI-Warteschlange (dort läuft gerade etwas anderes)", von, wartet=True)
        time.sleep(0.5)
    eintrag = h[pid]
    st = eintrag.get("status", {})
    if st.get("status_str") == "error":
        meldung = ""
        for m in st.get("messages", []):
            if m[0] in ("execution_error", "execution_interrupted"):
                meldung = str(m[1].get("exception_message", m[1]))[:1500]
        raise ComfyFehler("ComfyUI-Fehler: " + meldung)
    return comfy._ergebnisdatei(eintrag, Path(ziel), ENDUNGEN)


# ---------------------------------------------------------------------------------------------- Varianten
def varianten(projekt: str, tid: str) -> dict[int, list[int]]:
    """{variante: [versionen …]} eines Ton-Objekts (Versionen ohne Feld ``variante`` zählen als Variante 1)."""
    from core.dienste import ton
    td = ton.ton_pfad(projekt, tid)
    out: dict[int, list[int]] = {}
    for n in ton.versionen_liste(td):
        man = ton.manifest_lesen(td / "versionen" / f"v{n}")
        out.setdefault(int(man.get("variante") or 1), []).append(n)
    return dict(sorted(out.items()))


def naechste_variante(projekt: str, tid: str) -> int:
    v = varianten(projekt, tid)
    return (max(v) + 1) if v else 1


def letzte_erzeugung(projekt: str, tid: str) -> dict | None:
    """``erzeugung`` der neuesten erzeugten Version (für „Variante anlegen“ und „Neu erzeugen“)."""
    from core.dienste import ton
    td = ton.ton_pfad(projekt, tid)
    for n in reversed(ton.versionen_liste(td)):
        e = ton.manifest_lesen(td / "versionen" / f"v{n}").get("erzeugung")
        if isinstance(e, dict) and e.get("prompt"):
            return e
    t = d.json_lesen(td / "ton.json", {}) or {}
    if isinstance(t.get("erzeugung"), dict) and t["erzeugung"].get("prompt"):
        return t["erzeugung"]
    return None


def variante_aus_datei(projekt: str, tid: str, datei, lizenz: str | dict | None = None, notiz: str = "") -> dict:
    """Eine Tondatei als neue Variante (nächste Nummer) eines Ton-Objekts übernehmen."""
    from core.dienste import ton
    datei = Path(datei)
    td = ton.ton_pfad(projekt, tid)
    nr = naechste_variante(projekt, tid)
    kopie = d.kopieren(datei, td / "quellen" / datei.name)
    extra = {"variante": nr}
    if lizenz:
        extra["lizenz"] = lizenz if isinstance(lizenz, dict) else {"art": str(lizenz)}
    else:
        extra["lizenz"] = {"art": "eigen"}
    return ton.neue_version(projekt, tid, kopie, quelle_art="hand", notiz=notiz or f"Variante {nr} aus Datei",
                            eingaben=[f"quellen/{datei.name}"], extra=extra)


# ---------------------------------------------------------------------------------------------- Erzeugen
def eingaben_normal(dauer_s=None, varianten_=None, seed=None, steps=None) -> dict:
    dauer = float(dauer_s if dauer_s not in (None, "") else STANDARD["dauer_s"])
    dauer = round(min(DAUER_MAX, max(DAUER_MIN, dauer)), 3)
    n = int(varianten_ if varianten_ not in (None, "") else STANDARD["varianten"])
    n = min(VARIANTEN_MAX, max(1, n))
    s = int(seed) if seed not in (None, "") else random.randint(1, 2 ** 31 - 1)
    st = min(50, max(1, int(steps if steps not in (None, "") else STANDARD["steps"])))
    return {"dauer_s": dauer, "varianten": n, "seed": s, "steps": st}


def vorbereiten(projekt: str, beschreibung: str, prompt: str | None = None, tid: str | None = None, name: str = "",
                klasse: str | None = None, art: str = "sfx", bereich: str | None = None, **felder) -> dict:
    """Ton-Objekt für das Erzeugen bereitstellen (neu anlegen oder vorhandenes nehmen). Rückgabe ``ton.lade``.
    Felder: gruppe, aktion, bezug (Modell/Clip) – wie bei ``ton.anlegen``."""
    from core.dienste import ton
    beschreibung = str(beschreibung or "").strip()
    prompt = str(prompt or "").strip() or prompt_vorschlag(beschreibung)
    if not prompt:
        raise ValueError("Beschreib das Geräusch (z. B. „rostige Stahltür, langsam, Knarzen“).")
    if tid:
        t = ton.lade(projekt, tid)
        if t.get("art") not in ("sfx", "ambiente"):
            raise ValueError("Erzeugen geht nur für Geräusche und Ambiente.")
        neu = {"beschreibung": beschreibung} if beschreibung and not t.get("beschreibung") else {}
        ton.speichern(projekt, t["id"], **neu, lizenz=t.get("lizenz") or LIZENZ)
        return ton.lade(projekt, t["id"])
    if art not in ("sfx", "ambiente"):
        raise ValueError("Erzeugen geht nur für Geräusche und Ambiente.")
    name = str(name or "").strip() or (beschreibung or prompt)[:40]
    gut = {k: v for k, v in felder.items() if k in ("gruppe", "aktion", "bezug") and v}
    return ton.anlegen(projekt, name, art, bereich=bereich, klasse=klasse or None, beschreibung=beschreibung or prompt,
                       lizenz=LIZENZ, **gut)


def erzeugen(projekt: str, tid: str, prompt: str, dauer_s: float | None = None, varianten_: int | None = None,
             seed: int | None = None, steps: int | None = None, varianten_nr: list[int] | None = None,
             basis: int | None = None, beschreibung: str = "", comfy=None, lauf=None) -> dict:
    """Erzeugt Geräusche für ein vorhandenes Ton-Objekt (siehe ``vorbereiten``) → je Variante eine neue Version.

    ``varianten_nr``: welche Varianten entstehen (z. B. [2] = Variante 2 neu erzeugen); Standard: die nächsten freien
    Nummern (leeres Objekt: 1 … varianten_). Seeds: ``seed``, ``seed + 1`` … je Variante. ``basis``: Version, auf die sich
    eine neu erzeugte Variante bezieht (A/B im Detail).

    ``comfy``: ComfyUI-Instanz der App-Warteschlange (wird nur gestartet, nie beendet – das macht die Warteschlange).
    Ohne ``comfy`` wird eine eigene Steuerung auf Port 8188 benutzt und, falls wir sie gestartet haben, danach beendet.

    Rückgabe {ton, versionen [n …], varianten [nr …], ergebnisse [{version, variante, seed, messung, pruefung}], dauer_s}."""
    from core.dienste import stimmen, ton
    from core.motoren.comfyui import ComfyUI
    lauf = lauf or stimmen.Lauf()
    st = status()
    if not st["ok"]:
        raise GeraeuschFehler(st["text"])
    t = ton.lade(projekt, tid)
    prompt = str(prompt or "").strip()
    if not prompt:
        raise ValueError("Der Prompt fürs Modell ist leer.")
    e = eingaben_normal(dauer_s, varianten_, seed, steps)
    if varianten_nr:
        nummern = sorted({max(1, int(x)) for x in varianten_nr})
    else:
        start = naechste_variante(projekt, t["id"])
        nummern = list(range(start, start + e["varianten"]))
    eigene = comfy is None
    comfy = comfy or ComfyUI(pfade.werkstatt(), port=comfy_port())
    _graph, wf_quelle = workflow()
    selbst_gestartet = False
    t0 = time.time()
    ergebnisse = []
    with tempfile.TemporaryDirectory(prefix="knetomati_sfx_") as tmp:
        lauf.melde("Prüft die GPU …", 0.0)
        with _Sperre(lauf, comfy):
            try:
                if not comfy.laeuft():
                    lauf.melde("KI-Motor (ComfyUI) startet …", 0.03)
                    comfy.starten()
                    selbst_gestartet = True
                n_all = len(nummern)
                for i, nr in enumerate(nummern):
                    lauf.pruefen()
                    s = e["seed"] + i
                    von, bis = 0.08 + 0.85 * i / n_all, 0.08 + 0.85 * (i + 1) / n_all
                    g = graph_bauen(prompt, e["dauer_s"], s, e["steps"], prefix=f"audio/knetomati_sfx_{uuid.uuid4().hex[:8]}")
                    roh = graph_ausfuehren(comfy, g, Path(tmp) / f"variante_{nr}.flac", lauf, von, bis,
                                           f"🎲 Variante {nr} ({i + 1}/{n_all})")
                    ergebnisse.append((nr, s, roh))
            finally:
                if eigene:
                    try:
                        comfy.freigeben()
                    finally:
                        if selbst_gestartet:
                            comfy.stoppen()
        lauf.melde("Speichert und misst …", 0.95)
        dauer_lauf = round(time.time() - t0, 1)
        vorher = varianten(projekt, t["id"])
        out = []
        for nr, s, roh in ergebnisse:
            info = {"herkunft": HERKUNFT, "modell": MODELL_DATEI, "textencoder": TEXTENCODER_DATEI, "prompt": prompt,
                    "beschreibung": beschreibung or t.get("beschreibung", ""), "dauer_s": e["dauer_s"], "seed": s,
                    "steps": e["steps"], "cfg": 1.0, "sampler": "lcm", "scheduler": "simple", "workflow": wf_quelle,
                    "comfyui": "eigene Instanz" if selbst_gestartet else "laufende Instanz", "dauer_lauf_s": dauer_lauf}
            b = basis if (basis is not None and len(ergebnisse) == 1) else ((vorher.get(nr) or [None])[-1])
            erg = ton.neue_version(projekt, t["id"], roh, quelle_art=HERKUNFT, basis=b,
                                   notiz=f"Erzeugt (Stable Audio 3 Small SFX), Variante {nr}, Seed {s}",
                                   eingaben=[f"prompt:{prompt}"],
                                   extra={"variante": nr, "erzeugung": info, "lizenz": dict(LIZENZ)})
            man = erg["manifest"]
            out.append({"version": erg["version"], "variante": nr, "seed": s, "messung": man.get("messung"),
                        "pruefung": man.get("pruefung")})
    ton.speichern(projekt, t["id"], erzeugung={"prompt": prompt, "beschreibung": beschreibung or t.get("beschreibung", ""),
                                               "dauer_s": e["dauer_s"], "steps": e["steps"]})
    lauf.melde(f"✓ {len(out)} Variante{'n' if len(out) != 1 else ''} erzeugt", 1.0)
    return {"ton": t["id"], "versionen": [o["version"] for o in out], "varianten": [o["variante"] for o in out],
            "ergebnisse": out, "dauer_s": round(time.time() - t0, 1), "seed": e["seed"], "prompt": prompt}


def variante_anlegen(projekt: str, tid: str, seed: int | None = None, comfy=None, lauf=None) -> dict:
    """Eine weitere Variante mit denselben Einstellungen wie die letzte Erzeugung (neuer Seed)."""
    e = letzte_erzeugung(projekt, tid)
    if not e:
        raise ValueError("Dieser Ton wurde nicht erzeugt – eine Variante geht hier nur aus einer Datei.")
    return erzeugen(projekt, tid, e["prompt"], e.get("dauer_s"), 1, seed, e.get("steps"),
                    beschreibung=e.get("beschreibung", ""), comfy=comfy, lauf=lauf)


def job_daten(projekt: str, tid: str, prompt: str, **kw) -> dict:
    """Daten für den Warteschlangen-Auftrag (Job-Art ``ton``) – nur JSON-Werte."""
    out = {"projekt": projekt, "ton": tid, "modell": "ton:" + str(tid), "prompt": prompt}
    for k in ("dauer_s", "varianten", "seed", "steps", "varianten_nr", "basis", "beschreibung", "auftrag", "name"):
        if kw.get(k) not in (None, "", []):
            out[k] = kw[k]
    return out


def job_ausfuehren(daten: dict, comfy, lauf) -> dict:
    """Ein Warteschlangen-Auftrag „Geräusch erzeugen“ (aus ``Warteschlange._job_ton``)."""
    return erzeugen(daten["projekt"], daten["ton"], daten["prompt"], daten.get("dauer_s"), daten.get("varianten"),
                    daten.get("seed"), daten.get("steps"), daten.get("varianten_nr"), daten.get("basis"),
                    daten.get("beschreibung", ""), comfy=comfy, lauf=lauf)


def klartext(e: BaseException) -> str:
    """Fehler in Alltagssprache (Technik steht im Protokoll)."""
    from core.dienste import stimmen
    from core.motoren.comfyui import ComfyFehler
    if isinstance(e, (GeraeuschFehler, stimmen.GpuBelegt, ValueError, FileNotFoundError, PermissionError)):
        return str(e)
    if isinstance(e, ComfyFehler):
        t = str(e)
        if "out of memory" in t.lower():
            return "Die Grafikkarte hatte nicht genug Speicher für das Geräusch. Bitte später noch einmal versuchen."
        return "Der KI-Motor konnte das Geräusch nicht erzeugen: " + t[:300]
    if isinstance(e, (urllib.error.URLError, ConnectionError, OSError)):
        return "Keine Verbindung zum KI-Motor (ComfyUI). Bitte noch einmal versuchen."
    return f"Das Erzeugen ist fehlgeschlagen ({type(e).__name__}). Einzelheiten stehen im Protokoll."

