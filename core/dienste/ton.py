"""Ton kneten (AU1): Ton-Objekte mit Versionen, Messen, Regler-Filterkette, Aufnahme, Musik und Lieferung.

Alles ohne Qt. Werkzeug ist ``ffmpeg`` (systemweit); numpy für Wellenform und Aufnahme, Pillow für die Bilder.

Ablage im Projekt (getrennt von den 3D-Modellen unter ``bereiche/``)::

    ton/zeilen.json                         Aufnahme-Textliste [{line_id, rolle, sprache, text, untertitel, ton?}]
    ton/<bereich>/bereich.json              {"id", "name"}
    ton/<bereich>/<ton_id>/ton.json         {"id","name","bereich","art","klasse","status","erstellt", …Zusatzfelder}
    ton/<bereich>/<ton_id>/quellen/         Originaldateien (Musik-Upload, Rohaufnahme)
    ton/<bereich>/<ton_id>/versionen/v<n>/
        ton.wav                             Master: WAV PCM 48 kHz / 24 bit
        manifest.json                       siehe ``manifest_schreiben``
        markierungen.json                   Wünsche [{nr, text, zeit_s|None, erledigt}]
        vorschau/wellenform.png

Ton-IDs sind im Projekt eindeutig (über alle Ton-Bereiche). Nach außen (Chat, Aufträge) heißt ein Ton-Objekt
``ton:<id>`` – so ist es nie mit einem 3D-Modell zu verwechseln. Alle Funktionen nehmen beide Schreibweisen.
"""
from __future__ import annotations

import difflib
import json
import math
import re
import shutil
import subprocess
import threading
import tomllib
from pathlib import Path

from core import pfade
from core.dienste import _datei as d

ARTEN = ("sfx", "stimme", "musik", "ambiente")
ART_TEXT = {"sfx": "Geräusch", "stimme": "Stimme", "musik": "Musik", "ambiente": "Ambiente"}
STATUS = ("text", "neu", "abnahme", "zurueck", "abgenommen", "bereitgestellt", "verworfen")
PRAEFIX = "ton:"
MASTER_RATE = 48000
MASTER_CODEC = "pcm_s24le"
AUDIO_ENDUNGEN = (".wav", ".ogg", ".mp3", ".flac", ".oga", ".opus", ".m4a", ".aif", ".aiff")
WELLENFORM = "vorschau/wellenform.png"

# Lautheitsklassen (Vorgaben der Spiel-Session, 26.12.): Ziel in LUFS-I (None = kein Ziel), Toleranz in LU,
# Spitzenbereich in dBFS (nur kurze SFX). Für alle Dateien gilt höchstens TRUE_PEAK_MAX dBTP nach dem Kodieren.
KLASSEN = {
    "sprache": {"text": "Funk und direkte Sprache", "lufs": -16.0, "toleranz": 2.0},
    "bewohner": {"text": "Bewohner und Rufe", "lufs": -20.0, "toleranz": 2.0},
    "gewirr": {"text": "Stimmengewirr", "lufs": -26.0, "toleranz": 2.0},
    "maschine": {"text": "Maschinenschleife", "lufs": -22.0, "toleranz": 2.0},
    "atmo": {"text": "Atmo / Ambiente", "lufs": -26.0, "toleranz": 2.0},
    "sfx_kurz": {"text": "Kurzes Geräusch (nach Gehör, Spitze −6 bis −3 dBFS)", "lufs": None, "spitze": (-6.0, -3.0)},
    "musik": {"text": "Musik (Originalpegel)", "lufs": None},
}
KLASSE_STANDARD = {"stimme": "sprache", "sfx": "sfx_kurz", "ambiente": "atmo", "musik": "musik"}
TRUE_PEAK_MAX = -1.0

# Lieferformat je Art (überschreibbar in projekt.toml [ton.lieferung.<art>]). kanaele 0 = wie die Quelle.
LIEFERUNG_STANDARD = {
    "sfx": {"format": "ogg", "abtastrate": 44100, "kanaele": 1, "qualitaet": 6, "bits": 16},
    "stimme": {"format": "wav", "abtastrate": 48000, "kanaele": 1, "qualitaet": 6, "bits": 16},
    "ambiente": {"format": "ogg", "abtastrate": 44100, "kanaele": 0, "qualitaet": 6, "bits": 16},
    "musik": {"format": "ogg", "abtastrate": 44100, "kanaele": 0, "qualitaet": 6, "bits": 16},
}
# Pfad der Datei im Paket – eine Vorlage je Klasse oder Art (projekt.toml [ton.pfade]). Platzhalter: {id} {name} {art}
# {klasse} {gruppe} {aktion} {nr} (Variante, zweistellig) {line_id} {sprache} {stimme} {rolle} {version} {endung}.
# Der Standard ist neutral; spielspezifische Pfade gehören ins Projektprofil, nicht in den Code.
PFAD_STANDARD = "ton/{art}/{id}.{endung}"

# Schieberegler: Schlüssel -> (Anzeige, min, max, Standard, Schritt, Einheit)
REGLER = {
    "lautstaerke_db": ("Lautstärke", -24.0, 12.0, 0.0, 0.5, "dB"),
    "tonhoehe_hs": ("Tonhöhe", -12.0, 12.0, 0.0, 0.5, "Halbtöne"),
    "tempo": ("Tempo", 0.5, 2.0, 1.0, 0.05, "×"),
    "hoehen_db": ("Höhen", -15.0, 15.0, 0.0, 0.5, "dB"),
    "tiefen_db": ("Tiefen", -15.0, 15.0, 0.0, 0.5, "dB"),
    "hall": ("Hall", 0.0, 100.0, 0.0, 1.0, "%"),
    "funk": ("Funk-Filter", 0.0, 100.0, 0.0, 1.0, "%"),
    "einblenden_s": ("Einblenden", 0.0, 5.0, 0.0, 0.05, "s"),
    "ausblenden_s": ("Ausblenden", 0.0, 5.0, 0.0, 0.05, "s"),
    "trim_anfang_s": ("Anfang wegschneiden", 0.0, 30.0, 0.0, 0.01, "s"),
    "trim_ende_s": ("Ende wegschneiden", 0.0, 30.0, 0.0, 0.01, "s"),
}
# Stimmen werden trocken geliefert (das Spiel macht den Funkfilter): diese Regler wirken bei Stimmen nur im Vorhören.
NUR_VORSCHAU = {"stimme": ("funk", "hall")}

_SPERRE = threading.Lock()


# ---------------------------------------------------------------------------------------------- Grundlagen
def ffmpeg_bin() -> str:
    return shutil.which("ffmpeg") or ""


def verfuegbar() -> tuple[bool, str]:
    if not ffmpeg_bin():
        return False, "ffmpeg fehlt – ohne ffmpeg kann Knet-O-MatI keinen Ton bearbeiten."
    return True, "bereit"


def _ff(*args, eingabe: bytes | None = None, timeout: float = 300) -> subprocess.CompletedProcess:
    exe = ffmpeg_bin()
    if not exe:
        raise RuntimeError("ffmpeg fehlt")
    r = subprocess.run([exe, "-hide_banner", "-nostdin", *map(str, args)], input=eingabe, capture_output=True,
                       timeout=timeout)
    return r


def _ff_ok(*args, **kw) -> subprocess.CompletedProcess:
    r = _ff(*args, **kw)
    if r.returncode != 0:
        fehler = r.stderr.decode("utf-8", "replace").strip().splitlines()[-3:]
        raise RuntimeError("ffmpeg: " + " | ".join(fehler))
    return r


def ton_id(x: str) -> str:
    """„ton:abc“ oder „abc“ -> „abc“."""
    x = str(x or "").strip()
    return x[len(PRAEFIX):] if x.startswith(PRAEFIX) else x


def schluessel(tid: str) -> str:
    """Bezeichnung nach außen (Chat-Bezug, Auftrag): „ton:<id>“."""
    return PRAEFIX + ton_id(tid)


def ist_ton(modell: str | None) -> bool:
    return str(modell or "").startswith(PRAEFIX)


def _projekt_dir(projekt: str) -> Path:
    from core.dienste import projekte
    return projekte.projekt_pfad(projekt)


def wurzel(projekt: str) -> Path:
    return _projekt_dir(projekt) / "ton"


# ---------------------------------------------------------------------------------------------- Profil
def profil(projekt: str | None) -> dict:
    """Ton-Profil des Projekts: Standards, überschrieben von ``projekt.toml`` → ``[ton]``.

    ``{"abtastrate", "bits", "lautheit": {klasse: lufs}, "lieferung": {art: {...}}, "pfade": {klasse|art: vorlage}}``"""
    out = {"abtastrate": MASTER_RATE, "bits": 24,
           "lautheit": {k: v["lufs"] for k, v in KLASSEN.items()},
           "lieferung": {k: dict(v) for k, v in LIEFERUNG_STANDARD.items()},
           "pfade": {}, "true_peak_max": TRUE_PEAK_MAX}
    if not projekt:
        return out
    try:
        from core.dienste import projekte
        t = projekte.lade(projekt).get("ton") or {}
    except (OSError, tomllib.TOMLDecodeError):
        t = {}
    if not isinstance(t, dict):
        return out
    for k in ("abtastrate", "bits", "true_peak_max"):
        if isinstance(t.get(k), (int, float)) and not isinstance(t.get(k), bool):
            out[k] = t[k]
    for k, v in (t.get("lautheit") or {}).items():
        if isinstance(v, (int, float)):
            out["lautheit"][k] = float(v)
    fmt = t.get("format") or {}                       # Kurzform: [ton.format] sfx = "wav"
    for art, f in fmt.items():
        if art in out["lieferung"] and isinstance(f, str):
            out["lieferung"][art]["format"] = f.lower()
    for art, werte in (t.get("lieferung") or {}).items():
        if isinstance(werte, dict):
            out["lieferung"].setdefault(art, dict(LIEFERUNG_STANDARD["sfx"])).update(werte)
    for k, v in (t.get("pfade") or {}).items():
        if isinstance(v, str) and v.strip():
            out["pfade"][k] = v.strip()
    return out


def ziel_lufs(projekt: str | None, klasse: str) -> float | None:
    return profil(projekt)["lautheit"].get(klasse, (KLASSEN.get(klasse) or {}).get("lufs"))


# ---------------------------------------------------------------------------------------------- Messen
def info(datei) -> dict:
    """{abtastrate, kanaele, laenge_s, codec, bits} über ffprobe (Rückfall: ffmpeg -i)."""
    datei = Path(datei)
    probe = shutil.which("ffprobe")
    if probe:
        r = subprocess.run([probe, "-v", "error", "-select_streams", "a:0", "-show_entries",
                            "stream=sample_rate,channels,duration,bits_per_sample,bits_per_raw_sample,codec_name:format=duration",
                            "-of", "json", str(datei)], capture_output=True, timeout=60)
        if r.returncode == 0:
            j = json.loads(r.stdout or b"{}")
            s = (j.get("streams") or [{}])[0]
            dauer = s.get("duration") or (j.get("format") or {}).get("duration") or 0
            bits = int(s.get("bits_per_sample") or s.get("bits_per_raw_sample") or 0)
            if not s:
                raise ValueError(f"Keine Tonspur in {datei.name}")
            return {"abtastrate": int(s.get("sample_rate") or 0), "kanaele": int(s.get("channels") or 0),
                    "laenge_s": round(float(dauer), 4), "codec": s.get("codec_name", ""), "bits": bits}
    pcm = pcm_lesen(datei, rate=8000, mono=True)
    return {"abtastrate": 0, "kanaele": 0, "laenge_s": round(len(pcm) / 8000, 4), "codec": "", "bits": 0}


def _zahl(text: str, muster: str) -> float | None:
    m = re.search(muster, text)
    if not m:
        return None
    w = m.group(1)
    if "inf" in w:
        return -math.inf
    return float(w)


def messen(datei) -> dict:
    """Lautheit und Spitze nach EBU R128 (ffmpeg ``ebur128``) plus Länge.

    {laenge_s, lufs (None bei zu kurzen/stillen Dateien), lra, spitze_dbfs (Sample), true_peak_dbtp, abtastrate, kanaele}"""
    i = info(datei)
    r = _ff_ok("-nostats", "-i", datei, "-af", "ebur128=peak=sample+true", "-f", "null", "-")
    text = r.stderr.decode("utf-8", "replace")
    teil = text.split("Summary:")[-1]
    lufs = _zahl(teil, r"I:\s*(-?[\d.]+|-?inf)\s*LUFS")
    lra = _zahl(teil, r"LRA:\s*(-?[\d.]+)\s*LU")
    sp = re.search(r"Sample peak:\s*Peak:\s*(-?[\d.]+|-?inf)", teil)
    tp = re.search(r"True peak:\s*Peak:\s*(-?[\d.]+|-?inf)", teil)

    def wert(m):
        if not m:
            return None
        return None if "inf" in m.group(1) else round(float(m.group(1)), 2)
    if lufs is not None and (lufs == -math.inf or lufs <= -69.9):
        lufs = None
    return {"laenge_s": i["laenge_s"], "abtastrate": i["abtastrate"], "kanaele": i["kanaele"],
            "lufs": None if lufs is None else round(lufs, 2), "lra": lra,
            "spitze_dbfs": wert(sp), "true_peak_dbtp": wert(tp)}


def pcm_lesen(datei, rate: int = 8000, mono: bool = True, start_s: float = 0.0, dauer_s: float | None = None):
    """Ton als numpy-Array float32 (mono: 1-D, sonst [n, kanäle]) über ffmpeg."""
    import numpy as np
    args = []
    if start_s:
        args += ["-ss", f"{start_s:.4f}"]
    args += ["-i", datei]
    if dauer_s is not None:
        args += ["-t", f"{dauer_s:.4f}"]
    if mono:
        args += ["-ac", "1"]
    args += ["-ar", str(rate), "-f", "f32le", "-acodec", "pcm_f32le", "-"]
    r = _ff_ok("-loglevel", "error", *args)
    a = np.frombuffer(r.stdout, dtype="<f4").copy()
    return a


def huellkurve(datei, punkte: int = 1200, rate: int = 8000):
    """(min, max)-Paare je Bildpunkt für die Wellenform: numpy-Array [punkte, 2] (Werte −1…1) und Länge in s."""
    import numpy as np
    a = pcm_lesen(datei, rate=rate, mono=True)
    laenge = len(a) / rate
    if not len(a):
        return np.zeros((punkte, 2), dtype="float32"), 0.0
    n = max(1, punkte)
    grenzen = np.linspace(0, len(a), n + 1).astype(int)
    out = np.zeros((n, 2), dtype="float32")
    for i in range(n):
        s = a[grenzen[i]:max(grenzen[i + 1], grenzen[i] + 1)]
        out[i] = (float(s.min()), float(s.max()))
    return out, laenge


def wellenform_png(datei, ziel=None, breite: int = 1200, hoehe: int = 240, marken: list[float] | None = None) -> bytes:
    """Wellenform als PNG (dunkler Grund, orange Linie, Sekundenraster). Mit ``ziel`` wird sie auch gespeichert."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    huelle, laenge = huellkurve(datei, breite)
    img = Image.new("RGB", (breite, hoehe), (24, 16, 44))
    g = ImageDraw.Draw(img)
    mitte = hoehe / 2
    if laenge > 0:
        schritt = 1.0 if laenge <= 20 else (5.0 if laenge <= 120 else 30.0)
        t = schritt
        while t < laenge:
            x = int(t / laenge * breite)
            g.line([(x, 0), (x, hoehe)], fill=(52, 40, 88))
            g.text((x + 3, 3), f"{t:g}s", fill=(130, 118, 180))
            t += schritt
    g.line([(0, mitte), (breite, mitte)], fill=(70, 56, 110))
    for x, (lo, hi) in enumerate(huelle):
        g.line([(x, mitte - hi * (mitte - 4)), (x, mitte - lo * (mitte - 4))], fill=(255, 138, 42))
    for zt in marken or []:
        if laenge > 0:
            x = int(zt / laenge * breite)
            g.line([(x, 0), (x, hoehe)], fill=(0, 230, 255), width=2)
    puffer = BytesIO()
    img.save(puffer, "PNG")
    b = puffer.getvalue()
    if ziel is not None:
        d.schreiben(Path(ziel), b)
    return b


def spektrogramm_png(datei, breite: int = 1200, hoehe: int = 360) -> bytes:
    """Spektrogramm (ffmpeg ``showspectrumpic``, logarithmische Frequenzachse) als PNG."""
    r = _ff_ok("-loglevel", "error", "-i", datei, "-lavfi",
               f"showspectrumpic=s={breite}x{hoehe}:legend=1:fscale=log:color=fire", "-f", "image2", "-vcodec", "png", "-")
    return r.stdout


# ---------------------------------------------------------------------------------------------- Regler → Filterkette
def regler_normal(regler: dict | None) -> dict:
    """Bekannte Regler mit Grenzen; unbekannte fallen weg. Fehlende stehen auf Standard."""
    out = {}
    for k, (_t, lo, hi, std, _s, _e) in REGLER.items():
        v = (regler or {}).get(k, std)
        try:
            v = float(v)
        except (TypeError, ValueError):
            v = std
        out[k] = round(min(hi, max(lo, v)), 4)
    return out


def regler_geaendert(regler: dict | None) -> dict:
    """Nur die Regler, die nicht auf Standard stehen."""
    n = regler_normal(regler)
    return {k: v for k, v in n.items() if abs(v - REGLER[k][3]) > 1e-9}


def _atempo(f: float) -> list[str]:
    teile = []
    while f > 2.0:
        teile.append("atempo=2.0")
        f /= 2.0
    while f < 0.5:
        teile.append("atempo=0.5")
        f /= 0.5
    if abs(f - 1.0) > 1e-6:
        teile.append(f"atempo={f:.5f}")
    return teile


def filterkette(regler: dict | None, laenge_s: float, art: str = "sfx", vorschau: bool = True) -> tuple[str, list[str]]:
    """ffmpeg-Filterkette (``-af``) aus den Reglern. ``vorschau=False`` lässt bei Stimmen die Effekte weg, die nur zum
    Vorhören dienen (NUR_VORSCHAU). Rückgabe (kette, ausgelassene_regler); leere Kette = „anull“."""
    r = regler_normal(regler)
    weg = [] if vorschau else [k for k in NUR_VORSCHAU.get(art, ()) if abs(r[k] - REGLER[k][3]) > 1e-9]
    for k in weg:
        r[k] = REGLER[k][3]
    f: list[str] = []
    a, e = r["trim_anfang_s"], r["trim_ende_s"]
    rest = max(0.05, laenge_s - a - e)
    if a > 0 or e > 0:
        f += [f"atrim=start={a:.4f}:end={a + rest:.4f}", "asetpts=PTS-STARTPTS"]
    f += _atempo(r["tempo"])
    if abs(r["tonhoehe_hs"]) > 1e-6:
        faktor = 2 ** (r["tonhoehe_hs"] / 12)
        f.append(f"rubberband=pitch={faktor:.5f}:formant=shifted")
    if abs(r["tiefen_db"]) > 1e-6:
        f.append(f"bass=g={r['tiefen_db']:.2f}:f=150")
    if abs(r["hoehen_db"]) > 1e-6:
        f.append(f"treble=g={r['hoehen_db']:.2f}:f=3500")
    if r["funk"] > 0:
        s = r["funk"] / 100
        lo, hi = 150 + 250 * s, 7000 - 3600 * s           # bei 100 %: 400–3400 Hz
        f += [f"highpass=f={lo:.0f}:poles=2", f"lowpass=f={hi:.0f}:poles=2",
              f"volume={1 + 3 * s:.3f}", "asoftclip=type=atan", f"volume={1 / (1 + 1.5 * s):.3f}"]
    if r["hall"] > 0:
        h = r["hall"] / 100
        f.append(f"aecho=0.85:{0.55 + 0.3 * h:.3f}:{40 + 40 * h:.0f}|{90 + 90 * h:.0f}|{150 + 150 * h:.0f}:"
                 f"{0.45 * h:.3f}|{0.32 * h:.3f}|{0.22 * h:.3f}")
    if abs(r["lautstaerke_db"]) > 1e-6:
        f.append(f"volume={r['lautstaerke_db']:.2f}dB")
    neu_laenge = rest / r["tempo"]
    if r["einblenden_s"] > 0:
        f.append(f"afade=t=in:st=0:d={min(r['einblenden_s'], neu_laenge):.3f}")
    if r["ausblenden_s"] > 0:
        dd = min(r["ausblenden_s"], neu_laenge)
        f.append(f"afade=t=out:st={max(0.0, neu_laenge - dd):.3f}:d={dd:.3f}")
    return (",".join(f) or "anull"), weg


def rendern(quelle, ziel, regler: dict | None, art: str = "sfx", vorschau: bool = True,
            codec: str = MASTER_CODEC, rate: int = MASTER_RATE) -> dict:
    """Wendet die Regler auf ``quelle`` an und schreibt ``ziel`` (WAV). Rückgabe {kette, ausgelassen}."""
    quelle, ziel = Path(quelle), Path(ziel)
    laenge = info(quelle)["laenge_s"]
    kette, weg = filterkette(regler, laenge, art, vorschau)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_name(".tmp_" + ziel.name)
    _ff_ok("-loglevel", "error", "-y", "-i", quelle, "-af", kette, "-ar", rate, "-c:a", codec, tmp)
    tmp.replace(ziel)
    return {"kette": kette, "ausgelassen": weg}


def nach_master(quelle, ziel, filter_: str | None = None) -> Path:
    """Beliebige Tondatei → Master-WAV (48 kHz, 24 bit, Kanäle wie die Quelle)."""
    ziel = Path(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_name(".tmp_" + ziel.name)
    args = ["-loglevel", "error", "-y", "-i", quelle, "-vn"]
    if filter_:
        args += ["-af", filter_]
    _ff_ok(*args, "-ar", MASTER_RATE, "-c:a", MASTER_CODEC, tmp)
    tmp.replace(ziel)
    return ziel


# ---------------------------------------------------------------------------------------------- Ablage
def bereich_anlegen(projekt: str, name: str) -> str:
    bid = d.slug(name)
    p = wurzel(projekt) / bid / "bereich.json"
    if not p.is_file():
        d.json_schreiben(p, {"id": bid, "name": name})
    return bid


def _alle_dirs(projekt: str) -> list[Path]:
    w = wurzel(projekt)
    if not w.is_dir():
        return []
    out = []
    for b in sorted(w.iterdir()):
        if b.is_dir():
            out += [t for t in sorted(b.iterdir()) if t.is_dir() and (t / "ton.json").is_file()]
    return out


def ton_pfad(projekt: str, tid: str) -> Path:
    tid = ton_id(tid)
    for p in _alle_dirs(projekt):
        if p.name == tid:
            return p
    raise FileNotFoundError(f"Ton-Objekt nicht gefunden: {tid}")


def versionen_liste(tdir: Path) -> list[int]:
    vd = Path(tdir) / "versionen"
    if not vd.is_dir():
        return []
    return sorted(int(p.name[1:]) for p in vd.iterdir() if p.is_dir() and p.name[1:].isdigit() and p.name[0] == "v")


def version_pfad(projekt: str, tid: str, n: int | None = None) -> Path:
    td = ton_pfad(projekt, tid)
    vs = versionen_liste(td)
    if n is None:
        if not vs:
            raise FileNotFoundError(f"{ton_id(tid)} hat noch keine Version")
        n = vs[-1]
    p = td / "versionen" / f"v{int(n)}"
    if not p.is_dir():
        raise FileNotFoundError(f"Version nicht gefunden: {ton_id(tid)} v{n}")
    return p


def lade(projekt: str, tid: str) -> dict:
    """ton.json + Versionen + Manifest der neuesten Version."""
    td = ton_pfad(projekt, tid)
    t = d.json_lesen(td / "ton.json", {})
    t["versionen"] = versionen_liste(td)
    t["schluessel"] = schluessel(t.get("id", td.name))
    t["manifest"] = manifest_lesen(td / "versionen" / f"v{t['versionen'][-1]}") if t["versionen"] else {}
    return t


def speichern(projekt: str, tid: str, **felder) -> dict:
    td = ton_pfad(projekt, tid)
    t = d.json_lesen(td / "ton.json", {})
    t.update(felder)
    d.json_schreiben(td / "ton.json", t)
    return t


def liste(projekt: str, art: str | None = None) -> list[dict]:
    """Alle Ton-Objekte des Projekts (kurz): [{id, schluessel, name, bereich, art, klasse, status, versionen, laenge_s,
    lufs, true_peak_dbtp, version, varianten (Anzahl), …}]"""
    out = []
    for td in _alle_dirs(projekt):
        t = d.json_lesen(td / "ton.json", {})
        if art and t.get("art") != art:
            continue
        vs = versionen_liste(td)
        man = manifest_lesen(td / "versionen" / f"v{vs[-1]}") if vs else {}
        m = man.get("messung") or {}
        nrn = {int(manifest_lesen(td / "versionen" / f"v{n}").get("variante") or 1) for n in vs}   # AU3: Varianten
        out.append({"id": td.name, "schluessel": schluessel(td.name), "name": t.get("name", td.name),
                    "bereich": td.parent.name, "art": t.get("art", "sfx"), "klasse": t.get("klasse", ""),
                    "status": man.get("status") or t.get("status", "neu"), "versionen": vs,
                    "version": vs[-1] if vs else None, "laenge_s": m.get("laenge_s"), "lufs": m.get("lufs"),
                    "true_peak_dbtp": m.get("true_peak_dbtp"), "rolle": t.get("rolle", ""), "line_id": t.get("line_id", ""),
                    "sprache": t.get("sprache", ""), "varianten": len(nrn),
                    "erstellt": t.get("erstellt", "")})
    return out


ZUSATZ = ("klasse", "gruppe", "aktion", "rolle", "line_id", "sprache", "untertitel", "text", "zielstimme", "stimme",
          "titel", "stimmung", "bpm", "schleife", "bezug", "lizenz", "freigabe", "beschreibung", "variante")


def anlegen(projekt: str, name: str, art: str = "sfx", bereich: str | None = None, datei=None, **felder) -> dict:
    """Neues Ton-Objekt. Mit ``datei`` wird sie gleich als v1 übernommen (Master 48 kHz/24 bit, Original in quellen/).

    Zusatzfelder (ZUSATZ) landen in ton.json und im Manifest. Musik braucht ``lizenz`` (Lizenz bzw. Quelle),
    Stimmen brauchen spätestens zur Lieferung ``freigabe`` (Einwilligung der sprechenden Person)."""
    if art not in ARTEN:
        raise ValueError(f"Unbekannte Ton-Art: {art} (erlaubt: {', '.join(ARTEN)})")
    if art == "musik" and datei is not None and not _lizenz_text(felder.get("lizenz")):
        raise ValueError("Bei Musik ist Lizenz bzw. Quelle Pflicht")
    _projekt_dir(projekt)
    bid = bereich_anlegen(projekt, bereich or art)
    with _SPERRE:
        vorhanden = {p.name for p in _alle_dirs(projekt)}
        tid = d.eindeutig(d.slug(felder.pop("id", None) or name), lambda k: k in vorhanden)
        td = wurzel(projekt) / bid / tid
        (td / "versionen").mkdir(parents=True)
        (td / "quellen").mkdir()
        t = {"id": tid, "name": name, "bereich": bid, "art": art, "klasse": felder.get("klasse") or KLASSE_STANDARD[art],
             "status": "neu" if datei is not None else "text", "erstellt": d.jetzt()}
        for k in ZUSATZ:
            if k in felder and felder[k] not in (None, "") and k != "klasse":
                t[k] = felder[k]
        if art == "stimme":                            # Zielstimme der Stimmumwandlung (AU2, core/dienste/stimmen.py)
            t.setdefault("zielstimme", "")
        d.json_schreiben(td / "ton.json", t)
    if datei is not None:
        quelle = Path(datei)
        kopie = d.kopieren(quelle, td / "quellen" / quelle.name)
        neue_version(projekt, tid, kopie, quelle_art=felder.get("quelle_art", "hand"),
                     notiz=felder.get("notiz", "übernommen"), eingaben=[f"quellen/{quelle.name}"])
    return lade(projekt, tid)


def _lizenz_text(lic) -> str:
    if isinstance(lic, dict):
        return str(lic.get("art") or lic.get("quelle") or lic.get("text") or "").strip()
    return str(lic or "").strip()


def manifest_lesen(vd) -> dict:
    return d.json_lesen(Path(vd) / "manifest.json", {}) or {}


def manifest_aendern(vd, **felder) -> dict:
    m = manifest_lesen(vd)
    m.update(felder)
    d.json_schreiben(Path(vd) / "manifest.json", m)
    return m


def neue_version(projekt: str, tid: str, wav, regler: dict | None = None, quelle_art: str = "hand", notiz: str = "",
                 basis: int | None = None, eingaben: list | None = None, filter_: str | None = None,
                 extra: dict | None = None, status: str = "abnahme") -> dict:
    """Legt v<n+1> an: ``wav`` → Master ton.wav (optional mit ``filter_``), misst, Wellenform, Manifest.

    Manifest: {ton, version, art, klasse, quelle (ki|hand|aufnahme|fremd|umwandlung|tts), erstellt, status, basis, regler,
    nur_vorschau, kette, messung {laenge_s, lufs, true_peak_dbtp, spitze_dbfs, lra, abtastrate, kanaele},
    master {format, abtastrate, bits}, lizenz, freigabe, bezug, Zusatzfelder (rolle, text, line_id …), dateien {sha256}}."""
    td = ton_pfad(projekt, tid)
    t = d.json_lesen(td / "ton.json", {})
    with _SPERRE:
        vs = versionen_liste(td)
        n = (vs[-1] + 1) if vs else 1
        vd = td / "versionen" / f"v{n}"
        (vd / "vorschau").mkdir(parents=True)
    nach_master(wav, vd / "ton.wav", filter_)
    m = messen(vd / "ton.wav")
    wellenform_png(vd / "ton.wav", vd / WELLENFORM)
    geaendert = regler_geaendert(regler)
    man = {"ton": t.get("id", td.name), "version": n, "art": t.get("art"), "klasse": t.get("klasse"),
           "quelle": quelle_art, "erstellt": d.jetzt(), "status": status, "notiz": notiz,
           "basis": basis, "regler": geaendert,
           "nur_vorschau": [k for k in NUR_VORSCHAU.get(t.get("art"), ()) if k in geaendert],
           "messung": m, "master": {"format": "wav", "abtastrate": MASTER_RATE, "bits": 24},
           "eingaben": list(eingaben or []), "dateien": {"ton.wav": d.sha256_datei(vd / "ton.wav")}}
    for k in ZUSATZ:
        if k in t and k not in ("klasse",):
            man[k] = t[k]
    if basis is not None:                              # AU3: Variante und Erzeugung der Basis gelten weiter
        bman = manifest_lesen(td / "versionen" / f"v{int(basis)}")
        for k in ("variante", "erzeugung"):
            if bman.get(k) is not None:
                man[k] = bman[k]
        if isinstance(bman.get("lizenz"), dict) and (bman.get("erzeugung") or not man.get("lizenz")):
            man["lizenz"] = bman["lizenz"]
    if extra:
        man.update(extra)
    man["pruefung"] = pruefung(projekt, man)
    d.json_schreiben(vd / "manifest.json", man)
    speichern(projekt, td.name, status=status)
    return {"version": n, "pfad": str(vd), "manifest": man}


def bearbeiten(projekt: str, tid: str, regler: dict, basis: int | None = None, notiz: str = "",
               quelle_art: str = "hand") -> dict:
    """Regler auf eine Version anwenden (Standard: neueste) → neue Version. Bei Stimmen bleiben Funk und Hall nur
    „Vorschau“: sie stehen im Manifest (regler, nur_vorschau), sind aber nicht in ton.wav eingerechnet."""
    t = lade(projekt, tid)
    vd = version_pfad(projekt, tid, basis)
    n_basis = int(vd.name[1:])
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        ziel = Path(tmp) / "bearbeitet.wav"
        r = rendern(vd / "ton.wav", ziel, regler, t.get("art", "sfx"), vorschau=False)
        erg = neue_version(projekt, tid, ziel, regler=regler, quelle_art=quelle_art,
                           notiz=notiz or f"Regler auf v{n_basis}", basis=n_basis, extra={"kette": r["kette"]})
    return erg


def vorschau_rendern(projekt: str, tid: str, regler: dict, ziel, basis: int | None = None) -> dict:
    """Vorhör-Datei mit allen Reglern (auch den „nur Vorschau“-Effekten), 16 bit – für die App."""
    t = lade(projekt, tid)
    vd = version_pfad(projekt, tid, basis)
    return rendern(vd / "ton.wav", ziel, regler, t.get("art", "sfx"), vorschau=True, codec="pcm_s16le")


# ---------------------------------------------------------------------------------------------- Prüfung
def pruefung(projekt: str | None, man: dict) -> list[dict]:
    """Prüfpunkte einer Version: [{punkt, ok (True|False|None = Hinweis), text}]. Nichts wird automatisch angeglichen –
    die Prüfung misst nur und warnt (Vorgabe Spiel: keine Einzeldatei-Normalisierung bei SFX und Sprache)."""
    m = man.get("messung") or {}
    out = []
    lg = m.get("laenge_s") or 0
    out.append({"punkt": "laenge", "ok": lg > 0.02, "text": f"Länge {lg:.2f} s".replace(".", ",") if lg else "Kein Ton"})
    klasse = man.get("klasse") or KLASSE_STANDARD.get(man.get("art"), "sfx_kurz")
    k = KLASSEN.get(klasse, {})
    ziel = ziel_lufs(projekt, klasse) if klasse in KLASSEN or projekt else None
    lufs = m.get("lufs")
    if ziel is not None:
        tol = k.get("toleranz", 2.0)
        if lufs is None:
            out.append({"punkt": "lautheit", "ok": None, "text": f"Lautheit nicht messbar (zu kurz?) – Ziel {ziel:g} LUFS"})
        else:
            ok = abs(lufs - ziel) <= tol
            out.append({"punkt": "lautheit", "ok": ok,
                        "text": f"{lufs:.1f} LUFS – Ziel {ziel:g} ±{tol:g} ({k.get('text', klasse)})".replace(".", ",")
                        + ("" if ok else f"; mit dem Lautstärke-Regler um {ziel - lufs:+.1f} dB angleichen".replace(".", ","))})
    elif klasse == "musik":
        out.append({"punkt": "lautheit", "ok": None, "text": "Musik bleibt im Originalpegel"
                    + (f" ({lufs:.1f} LUFS)".replace(".", ",") if lufs is not None else "")})
    sp = m.get("spitze_dbfs")
    if k.get("spitze") and sp is not None:
        lo, hi = k["spitze"]
        ok_sp = lo - 0.5 <= sp <= hi + 0.5
        out.append({"punkt": "spitze", "ok": ok_sp,
                    "text": (f"Spitze {sp:.1f} dBFS – Richtwert {lo:g} bis {hi:g} dBFS"
                             + ("" if ok_sp else f"; mit dem Lautstärke-Regler um {(lo + hi) / 2 - sp:+.1f} dB angleichen")
                             ).replace(".", ",")})
    tp = m.get("true_peak_dbtp")
    grenze = profil(projekt)["true_peak_max"] if projekt else TRUE_PEAK_MAX
    if tp is not None:
        out.append({"punkt": "true_peak", "ok": tp <= grenze,
                    "text": f"True Peak {tp:.1f} dBTP – höchstens {grenze:g}".replace(".", ",")})
    art = man.get("art")
    if art == "musik":
        lic = _lizenz_text(man.get("lizenz"))
        out.append({"punkt": "lizenz", "ok": bool(lic), "text": f"Lizenz/Quelle: {lic}" if lic else "Lizenz bzw. Quelle fehlt (Pflicht)"})
    if art == "stimme":
        fr = man.get("freigabe") or {}
        ok = freigabe_ok(fr)
        if man.get("quelle") == "tts":                 # AU2: synthetisch gesprochen – keine sprechende Person
            out.append({"punkt": "freigabe", "ok": True,
                        "text": "Synthetisch gesprochen (Qwen3-TTS) – keine sprechende Person, keine Freigabe nötig"})
        elif ok and man.get("umwandlung") and not fr.get("umwandlung"):
            out.append({"punkt": "freigabe", "ok": False,
                        "text": f"{fr.get('person')} hat der Umwandlung der Stimme nicht zugestimmt (Freigabe ergänzen)"})
        else:
            out.append({"punkt": "freigabe", "ok": ok,
                        "text": (f"Freigabe von {fr.get('person')}: " + ", ".join(fr.get("verwendung") or []) if ok
                                 else "Freigabe der sprechenden Person fehlt (Pflicht für die Lieferung)")})
        if man.get("stimme_herkunft"):                 # AU2: Einwilligung bzw. Kennzeichen der Zielstimme
            from core.dienste import stimmen
            zok, ztext = stimmen.zielstimme_pruefen(projekt, man["stimme_herkunft"])
            out.append({"punkt": "zielstimme", "ok": zok, "text": ztext})
        if man.get("nur_vorschau"):
            out.append({"punkt": "trocken", "ok": True, "text": "Geliefert wird trocken: " + ", ".join(
                REGLER[k_][0] for k_ in man["nur_vorschau"]) + " nur im Vorhören (macht das Spiel)"})
    return out


def freigabe_ok(fr) -> bool:
    """Freigabe einer Stimme: {person, einwilligung: true, verwendung: [..], umwandlung: bool, datum?}."""
    return isinstance(fr, dict) and bool(str(fr.get("person") or "").strip()) and fr.get("einwilligung") is True


# ---------------------------------------------------------------------------------------------- Wünsche
def wuensche(vd) -> list[dict]:
    return d.json_lesen(Path(vd) / "markierungen.json", []) or []


def wunsch_hinzu(projekt: str, tid: str, text: str, zeit_s: float | None = None, version: int | None = None,
                 bis_s: float | None = None) -> dict:
    """Wunsch zu einer Version: mit ``zeit_s`` an einer Stelle im Zeitverlauf („bei 1,2 s …“), sonst allgemein."""
    text = str(text or "").strip()
    if not text:
        raise ValueError("Leerer Wunsch")
    vd = version_pfad(projekt, tid, version)
    ws = wuensche(vd)
    w = {"nr": max((x.get("nr", 0) for x in ws), default=0) + 1, "text": text,
         "zeit_s": None if zeit_s is None else round(float(zeit_s), 3), "erledigt": False, "erstellt": d.jetzt()}
    if bis_s is not None:
        w["bis_s"] = round(float(bis_s), 3)
    ws.append(w)
    d.json_schreiben(vd / "markierungen.json", ws)
    return w


def wunsch_erledigt(projekt: str, tid: str, nr: int, version: int | None = None, erledigt: bool = True) -> dict:
    vd = version_pfad(projekt, tid, version)
    ws = wuensche(vd)
    for w in ws:
        if w.get("nr") == int(nr):
            w["erledigt"] = bool(erledigt)
            d.json_schreiben(vd / "markierungen.json", ws)
            return w
    raise FileNotFoundError(f"Wunsch {nr} nicht gefunden")


def wunsch_loeschen(projekt: str, tid: str, nr: int, version: int | None = None) -> None:
    vd = version_pfad(projekt, tid, version)
    d.json_schreiben(vd / "markierungen.json", [w for w in wuensche(vd) if w.get("nr") != int(nr)])


def zeit_text(s: float | None) -> str:
    return "" if s is None else f"{s:.1f} s".replace(".", ",")


# ---------------------------------------------------------------------------------------------- Aufträge
def auftrag_zum_ton(projekt: str, tid: str) -> dict | None:
    from core.dienste import auftraege
    return auftraege.fuehrender(projekt, None, schluessel(tid))


def auftrag_anlegen(projekt: str, titel: str, art: str = "sfx", beschreibung: str = "", tid: str | None = None,
                    absender: str = "timo", **felder) -> dict:
    """Auftrag mit einem Ton-Objekt als Ziel (``ziel: "ton"``, ``modell: "ton:<id>"``). Fehlt das Ton-Objekt, wird es
    leer angelegt (Status „text“)."""
    from core.dienste import auftraege
    if tid:
        t = lade(projekt, tid)
    else:
        t = anlegen(projekt, titel, art, beschreibung=beschreibung, **felder)
    return auftraege.anlegen(projekt, {"titel": titel, "ziel": "ton", "bereich": t["bereich"],
                                       "modell": schluessel(t["id"]), "weg": "ki", "absender": absender,
                                       "beschreibung": beschreibung, "masse": []})


def _chat_bezug(projekt: str, tid: str, n: int | None, a: dict | None = None, nr: int | None = None) -> dict:
    b = {"bereich": "ton", "modell": schluessel(tid), "version": n}
    if a:
        b["auftrag"] = a["id"]
    if nr is not None:
        b["markierung"] = nr
    return b


def nachbessern(projekt: str, tid: str, version: int | None = None, text: str = "") -> dict:
    """Wünsche an die KI: jeder offene Wunsch wird eine Timo-Nachricht im Werkstatt-Chat (mit Wellenform-Bild),
    Version und Ton gehen auf „zurueck“, der führende Auftrag auf „zurueck“ (fehlt er, wird einer angelegt).
    Rückgabe {"auftrag", "nachrichten"}."""
    from core.dienste import auftraege, chat
    vd = version_pfad(projekt, tid, version)
    n = int(vd.name[1:])
    t = lade(projekt, tid)
    offen = [w for w in wuensche(vd) if not w.get("erledigt")]
    text = str(text or "").strip()
    if not offen and not text:
        raise ValueError("Keine Wünsche – erst einen Wunsch hinzufügen")
    a = auftrag_zum_ton(projekt, tid)
    bild = vd / WELLENFORM
    zusammen = []
    msgs = 0
    for w in offen:
        stelle = f"bei {zeit_text(w['zeit_s'])}: " if w.get("zeit_s") is not None else "(allgemein) "
        zusammen.append(stelle + w["text"])
        if w.get("zeit_s") is not None:
            b = wellenform_png(vd / "ton.wav", vd / "vorschau" / f"wunsch_{w['nr']}.png", marken=[w["zeit_s"]])
            bild_w = vd / "vorschau" / f"wunsch_{w['nr']}.png" if b else bild
        else:
            bild_w = bild
        chat.schreiben(projekt, "timo", f"🔊 {t.get('name')} v{n} – {stelle}{w['text']}", name="Timo",
                       bilder=[bild_w] if Path(bild_w).is_file() else [], bezug=_chat_bezug(projekt, tid, n, a, w["nr"]),
                       art="wunsch")
        msgs += 1
    if text:
        zusammen.append(text)
        chat.schreiben(projekt, "timo", f"🔊 {t.get('name')} v{n} – {text}", name="Timo",
                       bilder=[bild] if bild.is_file() else [], bezug=_chat_bezug(projekt, tid, n, a), art="wunsch")
        msgs += 1
    notiz = "; ".join(zusammen)
    manifest_aendern(vd, status="zurueck", anmerkung=notiz)
    speichern(projekt, tid, status="zurueck")
    if a:
        auftraege.status_setzen(projekt, a["id"], "zurueck", notiz)
    else:
        a = auftraege.anlegen(projekt, {"titel": f"Ton: {t.get('name')}", "ziel": "ton", "bereich": t["bereich"],
                                        "modell": schluessel(tid), "weg": "ki", "absender": "timo",
                                        "beschreibung": notiz, "masse": []})
        auftraege.status_setzen(projekt, a["id"], "zurueck", notiz)
    return {"auftrag": a["id"], "nachrichten": msgs}


def verwerfen(projekt: str, tid: str, version: int | None = None, grund: str = "") -> dict:
    vd = version_pfad(projekt, tid, version)
    man = manifest_aendern(vd, status="verworfen", **({"anmerkung": grund} if grund else {}))
    vs = versionen_liste(ton_pfad(projekt, tid))
    if all(manifest_lesen(ton_pfad(projekt, tid) / "versionen" / f"v{n}").get("status") == "verworfen" for n in vs):
        speichern(projekt, tid, status="verworfen")
    return man


def abnehmen(projekt: str, tid: str, version: int | None = None, notiz: str = "") -> dict:
    """Nur aus der App (Timo). Setzt „abgenommen“ und stellt bereit (Paket). Fehlt etwas Pflichtiges (Freigabe bei
    Stimmen, Lizenz bei Musik), wird nicht abgenommen (PermissionError)."""
    vd = version_pfad(projekt, tid, version)
    man = manifest_lesen(vd)
    fehlt = [p["text"] for p in pruefung(projekt, man) if p["punkt"] in ("freigabe", "lizenz", "zielstimme") and p["ok"] is False]
    if fehlt:
        raise PermissionError("Abnehmen geht noch nicht: " + "; ".join(fehlt))
    vorher = man.get("status", "abnahme")
    manifest_aendern(vd, status="abgenommen", **({"anmerkung": notiz} if notiz else {}))
    try:
        ziel = bereitstellen(projekt, tid, int(vd.name[1:]))
    except Exception:
        manifest_aendern(vd, status=vorher)
        raise
    return {"lieferung": ziel.name, "pfad": str(ziel)}


def felder_setzen(projekt: str, tid: str, version: int | None = None, **felder) -> dict:
    """Zusatzfelder (ZUSATZ) im Ton und – falls es Versionen gibt – im Manifest der Version setzen (z. B. Freigabe)."""
    gut = {k: v for k, v in felder.items() if k in ZUSATZ}
    speichern(projekt, tid, **gut)
    td = ton_pfad(projekt, tid)
    if versionen_liste(td):
        vd = version_pfad(projekt, tid, version)
        man = manifest_aendern(vd, **gut)
        man = manifest_aendern(vd, pruefung=pruefung(projekt, man))
        return man
    return lade(projekt, tid)


# ---------------------------------------------------------------------------------------------- Lieferung
class _Leer(dict):
    def __missing__(self, k):
        return ""


def lieferpfad(projekt: str | None, man: dict, endung: str, t: dict | None = None) -> str:
    """Relativer Pfad der Tondatei im Paket nach der Vorlage im Profil ([ton.pfade] klasse → art → Standard)."""
    pr = profil(projekt)
    vorlage = pr["pfade"].get(man.get("klasse") or "") or pr["pfade"].get(man.get("art") or "") or PFAD_STANDARD
    werte = _Leer({k: str(v) for k, v in {**(t or {}), **man}.items() if isinstance(v, (str, int, float))})
    werte["id"] = man.get("ton") or (t or {}).get("id", "")
    werte["endung"] = endung
    werte["nr"] = f"{int(man.get('variante') or 1):02d}"
    if not werte.get("sprache"):
        werte["sprache"] = "de"
    rel = vorlage.format_map(werte)
    if "{nr}" not in vorlage and int(man.get("variante") or 1) > 1:   # AU3: Varianten dürfen sich nicht überschreiben
        stamm, punkt, end = rel.rpartition(".")
        rel = f"{stamm}_{werte['nr']}.{end}" if punkt else f"{rel}_{werte['nr']}"
    rel = re.sub(r"/{2,}", "/", rel).strip("/")
    teile = [x for x in rel.split("/") if x not in ("", ".", "..")]
    return "/".join(teile)


def kodieren(quelle, ziel, art: str, lief: dict) -> Path:
    """Master → Lieferformat (ogg Vorbis mit Qualität, wav 16/24 bit, flac), Abtastrate und Kanäle laut Profil."""
    ziel = Path(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    args = ["-loglevel", "error", "-y", "-i", quelle, "-ar", int(lief.get("abtastrate") or MASTER_RATE)]
    if int(lief.get("kanaele") or 0) > 0:
        args += ["-ac", int(lief["kanaele"])]
    fmt = (lief.get("format") or "wav").lower()
    if fmt == "ogg":
        args += ["-c:a", "libvorbis", "-q:a", lief.get("qualitaet", 6)]
    elif fmt == "flac":
        args += ["-c:a", "flac"]
    elif fmt == "mp3":
        args += ["-c:a", "libmp3lame", "-q:a", 2]
    else:
        args += ["-c:a", "pcm_s24le" if int(lief.get("bits") or 16) == 24 else "pcm_s16le"]
    tmp = ziel.with_name(".tmp_" + ziel.name)
    _ff_ok(*args, "-f", {"ogg": "ogg", "flac": "flac", "mp3": "mp3"}.get(fmt, "wav"), tmp)
    tmp.replace(ziel)
    return ziel


def lieferung_name(tid: str, n: int) -> str:
    return f"ton_{ton_id(tid)}_v{int(n)}"


def bereitstellen(projekt: str, tid: str, n: int) -> Path:
    """Abgenommene Version einfrieren: ``lieferungen/ton_<id>_v<n>/`` mit der Tondatei im Lieferformat am Pfad aus dem
    Profil, ``manifest.json`` (mit Herkunft, Nutzungsrechten, Freigabe, Messung nach dem Kodieren), Wellenform und
    ``pruefsummen.sha256``; danach das ZIP über ``pakete.nach_bereitstellen``. Offene Aufträge des Tons → bereitgestellt."""
    from core.dienste import auftraege, pakete
    vd = version_pfad(projekt, tid, n)
    man = manifest_lesen(vd)
    if man.get("status") != "abgenommen":
        raise PermissionError(f"Version nicht abgenommen (Status: {man.get('status')})")
    t = lade(projekt, tid)
    art = man.get("art") or t.get("art", "sfx")
    lief = dict(profil(projekt)["lieferung"].get(art) or LIEFERUNG_STANDARD["sfx"])
    endung = {"ogg": "ogg", "flac": "flac", "mp3": "mp3"}.get(str(lief.get("format")).lower(), "wav")
    name = lieferung_name(tid, n)
    ziel = _projekt_dir(projekt) / "lieferungen" / name
    if ziel.exists():
        shutil.rmtree(ziel)
    ziel.mkdir(parents=True)
    rel = lieferpfad(projekt, man, endung, t)
    datei = kodieren(vd / "ton.wav", ziel / rel, art, lief)
    nach = messen(datei)
    lman = {k: v for k, v in man.items() if k not in ("dateien", "pruefung")}
    lman.update({"lieferung": {"datei": rel, **{k: lief.get(k) for k in ("format", "abtastrate", "kanaele", "qualitaet", "bits")},
                               "messung": nach, "trocken": bool(man.get("nur_vorschau"))},
                 "herkunft": {"quelle": man.get("quelle"), "eingaben": man.get("eingaben", []), "programm": "Knet-O-MatI",
                              **{k: man[k] for k in ("umwandlung", "tts", "erzeugung") if man.get(k)}},
                 "nutzungsrechte": _lizenz_block(man), "bezug": man.get("bezug")})
    tp = nach.get("true_peak_dbtp")
    if tp is not None and tp > profil(projekt)["true_peak_max"]:
        lman.setdefault("warnungen", []).append(f"True Peak nach dem Kodieren {tp:.1f} dBTP (über {profil(projekt)['true_peak_max']:g})")
    d.json_schreiben(ziel / "manifest.json", lman)
    if (vd / WELLENFORM).is_file():
        d.kopieren(vd / WELLENFORM, ziel / WELLENFORM)
    zeilen = []
    for p in sorted(x for x in ziel.rglob("*") if x.is_file()):
        r = p.relative_to(ziel).as_posix()
        zeilen.append(f"{d.sha256_datei(p)}  {r}")
    d.schreiben(ziel / "pruefsummen.sha256", "\n".join(zeilen) + "\n")
    speichern(projekt, tid, status="bereitgestellt")
    for a in auftraege.des_modells(projekt, None, schluessel(tid)):
        if a.get("status") in ("abnahme", "zurueck", "freigegeben", "in_arbeit", "eingang"):
            auftraege.status_setzen(projekt, a["id"], "bereitgestellt", f"Lieferung {name}")
    pakete.nach_bereitstellen(projekt, f"ton_{ton_id(tid)}", n)
    return ziel


def _lizenz_block(man: dict) -> dict:
    lic = man.get("lizenz")
    if isinstance(lic, dict):
        out = dict(lic)
    elif lic:
        out = {"art": str(lic)}
    else:
        out = {"art": "eigen" if man.get("quelle") in ("aufnahme", "hand", "ki", "umwandlung", "tts")
               and man.get("art") != "musik" else "unklar"}
    if man.get("art") == "stimme":
        out["freigabe"] = man.get("freigabe") or None
        if man.get("stimme_herkunft"):                 # AU2: Zielstimme (Einwilligung bzw. „synthetisch“)
            out["zielstimme"] = man["stimme_herkunft"]
    return out


# ---------------------------------------------------------------------------------------------- Aufnahme
class Aufnahme:
    """Mikrofon-Aufnahme 48 kHz mono über sounddevice (ohne Qt). ``pegel`` = letzter Spitzenwert 0…1.
    ``strom_fabrik(samplerate, channels, callback)`` ersetzt sounddevice (Tests)."""

    def __init__(self, rate: int = MASTER_RATE, strom_fabrik=None):
        self.rate = rate
        self._fabrik = strom_fabrik
        self._strom = None
        self._teile: list = []
        self.pegel = 0.0

    @staticmethod
    def verfuegbar() -> tuple[bool, str]:
        try:
            import sounddevice as sd
        except Exception as e:  # noqa: BLE001
            return False, f"sounddevice nicht nutzbar: {e}"
        try:
            if not any(x.get("max_input_channels", 0) > 0 for x in sd.query_devices()):
                return False, "Kein Mikrofon gefunden."
        except Exception as e:  # noqa: BLE001
            return False, f"Audiogeräte nicht lesbar: {e}"
        return True, "bereit"

    def _cb(self, daten, frames, zeit, status):
        import numpy as np
        self._teile.append(daten.copy())
        self.pegel = float(np.abs(daten).max()) if len(daten) else 0.0

    def start(self) -> None:
        self.stop()
        self._teile = []
        if self._fabrik is not None:
            self._strom = self._fabrik(self.rate, 1, self._cb)
        else:
            import sounddevice as sd
            self._strom = sd.InputStream(samplerate=self.rate, channels=1, dtype="float32", callback=self._cb)
        self._strom.start()

    def laeuft(self) -> bool:
        return self._strom is not None

    def stop(self):
        """Beendet die Aufnahme; Rückgabe numpy-Array (mono, float32) oder None."""
        if self._strom is None:
            return None
        try:
            self._strom.stop()
            self._strom.close()
        except Exception:  # noqa: BLE001
            pass
        self._strom = None
        import numpy as np
        if not self._teile:
            return None
        a = np.concatenate(self._teile)
        self._teile = []
        return a[:, 0] if a.ndim == 2 else a


def wav_schreiben(ziel, daten, rate: int = MASTER_RATE) -> Path:
    """numpy float (−1…1, mono) → WAV 24 bit über ffmpeg."""
    import numpy as np
    a = np.clip(np.asarray(daten, dtype="float32"), -1, 1)
    ziel = Path(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    _ff_ok("-loglevel", "error", "-y", "-f", "f32le", "-ar", rate, "-ac", 1, "-i", "-", "-c:a", MASTER_CODEC, ziel,
           eingabe=a.astype("<f4").tobytes())
    return ziel


# Automatik nach der Aufnahme: Stille vorn und hinten weg, leichte Rauschminderung. KEIN loudnorm (Vorgabe Spiel) –
# die Lautheit wird gemessen und angezeigt; Angleichen nur auf Wunsch über den Lautstärke-Regler.
AUFNAHME_KETTE = ("silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.08,"
                  "areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.15,areverse,"
                  "highpass=f=70,afftdn=nr=10:nf=-45")


# Mit deep-filter (AU2) entfällt afftdn – deep-filter ist die stärkere Rauschminderung, nur für Sprache gedacht.
AUFNAHME_KETTE_DF = ("silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.08,"
                     "areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.15,areverse,"
                     "highpass=f=70")


def aufnahme_speichern(projekt: str, roh_wav, zeile: dict, freigabe: dict | None = None, tid: str | None = None,
                       erkannt: str | None = None, entrauschen: bool = False) -> dict:
    """Rohaufnahme einer Textzeile → Ton-Objekt der Art „stimme“ (neu oder neue Version von ``tid``).

    ``zeile`` = {line_id, rolle, sprache, text, untertitel, klasse?, zielstimme?}. Rolle, Text usw. stehen im Manifest.
    ``erkannt``: was Whisper verstanden hat (mit Abweichung). ``entrauschen``: deep-filter statt afftdn (falls
    eingerichtet; sonst bleibt es bei afftdn und das steht in „automatik“)."""
    felder = {k: zeile.get(k) for k in ("line_id", "rolle", "sprache", "text", "untertitel") if zeile.get(k)}
    felder["zielstimme"] = zeile.get("zielstimme") or ""
    if freigabe:
        felder["freigabe"] = freigabe
    if zeile.get("klasse"):
        felder["klasse"] = zeile["klasse"]
    if tid is None:
        text = str(zeile.get("text") or "").strip()
        kurz = text if len(text) <= 40 else text[:38].rstrip() + " …"
        name = (f"{zeile['rolle']}: {kurz}" if zeile.get("rolle") else kurz) or zeile.get("line_id") or "Aufnahme"
        t = anlegen(projekt, name, "stimme", bereich=zeile.get("bereich") or "stimmen", id=zeilen_ton_id(zeile), **felder)
        tid = t["id"]
    else:
        felder_setzen(projekt, tid, **felder)
    td = ton_pfad(projekt, tid)
    roh_ziel = td / "quellen" / f"aufnahme_{d.jetzt()[:19].replace(':', '-')}.wav"
    d.kopieren(Path(roh_wav), roh_ziel)
    extra = {}
    if erkannt is not None:
        extra["erkannt"] = {"text": erkannt, **text_vergleich(zeile.get("text", ""), erkannt)}
    kette, quelle_ = AUFNAHME_KETTE, roh_ziel
    extra["automatik"] = "Stille getrimmt, Rauschminderung leicht (afftdn), keine Lautheits-Normalisierung"
    import tempfile
    with tempfile.TemporaryDirectory(prefix="knetomati_auf_") as tmp:
        if entrauschen:
            from core.dienste import stimmen
            try:
                quelle_ = stimmen.entrauschen(roh_ziel, Path(tmp) / "entrauscht.wav")
                kette = AUFNAHME_KETTE_DF
                extra["automatik"] = ("Stille getrimmt, entrauscht mit DeepFilterNet (deep-filter), "
                                      "keine Lautheits-Normalisierung")
            except Exception as e:  # noqa: BLE001 – Werkzeug fehlt o. ä.: afftdn bleibt
                extra["automatik"] += f"; deep-filter nicht genutzt: {str(e)[:160]}"
        erg = neue_version(projekt, tid, quelle_, quelle_art="aufnahme", notiz="Aufnahme", filter_=kette,
                           eingaben=[f"quellen/{roh_ziel.name}"], extra=extra)
    zeile_ton_setzen(projekt, zeile.get("line_id") or "", tid, zeile.get("sprache") or None)
    return {"ton": tid, **erg}


def zeilen_ton_id(zeile: dict | None) -> str | None:
    """Wunsch-ID des Ton-Objekts einer Zeile: line_id, bei anderen Sprachen als Deutsch mit „_<sprache>“."""
    lid = str((zeile or {}).get("line_id") or "").strip()
    if not lid:
        return None
    spr = str((zeile or {}).get("sprache") or "de").strip()
    return lid if spr in ("", "de") else f"{lid}_{spr}"


def _woerter(t: str) -> list[str]:
    t = t.lower()
    for k, v in {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}.items():
        t = t.replace(k, v)
    return re.findall(r"[a-z0-9]+", t)


def text_vergleich(soll: str, ist: str) -> dict:
    """Passt der gesprochene Text zur Zeile? {quote 0…1, passt (≥ 0,85), fehlt [Wörter], zuviel [Wörter]}."""
    a, b = _woerter(soll or ""), _woerter(ist or "")
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    fehlt, zuviel = [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op in ("delete", "replace"):
            fehlt += a[i1:i2]
        if op in ("insert", "replace"):
            zuviel += b[j1:j2]
    q = sm.ratio() if (a or b) else 1.0
    return {"quote": round(q, 3), "passt": q >= 0.85, "fehlt": fehlt, "zuviel": zuviel}


def transkribieren(wav, diktat=None) -> str:
    """Whisper (faster-whisper „small“, CPU) über das vorhandene Diktat-Modell. Langsam: nie im GUI-Thread aufrufen."""
    if diktat is None:
        from core.motoren.diktat import Diktat
        diktat = Diktat(pfade.werkstatt())
    diktat.modell_laden()
    audio = pcm_lesen(wav, rate=16000, mono=True)
    segmente, _ = diktat._modell.transcribe(audio, language="de", vad_filter=True)
    return " ".join(s.text.strip() for s in segmente).strip()


AUFNAHME_TIPPS = [
    ("🎙️ Abstand", "Etwa eine Handbreit (15–20 cm) vor dem Mikrofon sprechen, leicht seitlich an der Kapsel vorbei."),
    ("🧦 Pop-Schutz", "Pop-Filter oder Schaumstoff davor: „P“ und „B“ knallen sonst in die Membran."),
    ("🛋️ Raumhall", "Ein Kondensatormikrofon hört den ganzen Raum. Vorhänge zu, weiche Möbel nah, nicht in leere Ecken sprechen."),
    ("🔇 Ruhe", "Lüfter, Fenster und Kühlschrank leiser. Vor dem Sprechen eine Sekunde still sein – das hilft der Rauschminderung."),
    ("📈 Pegel", "Die Anzeige soll beim lauten Sprechen im grünen bis gelben Bereich bleiben, nie dauerhaft rot."),
]


# ---------------------------------------------------------------------------------------------- Zeilen (Aufnahmeliste)
def _zeilen_pfad(projekt: str) -> Path:
    return wurzel(projekt) / "zeilen.json"


def zeilen(projekt: str) -> list[dict]:
    return d.json_lesen(_zeilen_pfad(projekt), []) or []


def zeilen_setzen(projekt: str, liste_: list[dict]) -> list[dict]:
    """Ganze Liste speichern. Zeile = {line_id, rolle, sprache (de), text, untertitel, ton?}. Fehlt line_id, wird eine
    aus Rolle und Nummer gebildet; IDs bleiben eindeutig."""
    gesehen, out = set(), []
    for i, z in enumerate(liste_ or [], 1):
        if not isinstance(z, dict) or not str(z.get("text") or "").strip():
            continue
        spr = str(z.get("sprache") or "de").strip() or "de"
        lid = str(z.get("line_id") or "").strip() or f"{d.slug(z.get('rolle') or 'zeile')}.{i:02d}"
        lid = d.eindeutig(lid, lambda k: (k, spr) in gesehen)     # gleiche line_id je Sprache einmal (de/en)
        gesehen.add((lid, spr))
        e = {"line_id": lid, "rolle": str(z.get("rolle") or "").strip(), "sprache": spr,
             "text": str(z["text"]).strip(), "untertitel": str(z.get("untertitel") or z["text"]).strip()}
        for k in ("ton", "klasse", "zielstimme"):
            if z.get(k):
                e[k] = z[k]
        out.append(e)
    d.json_schreiben(_zeilen_pfad(projekt), out)
    return out


def zeile_hinzu(projekt: str, text: str, rolle: str = "", line_id: str = "", sprache: str = "de",
                untertitel: str = "") -> dict:
    z = zeilen(projekt)
    z.append({"line_id": line_id, "rolle": rolle, "sprache": sprache, "text": text, "untertitel": untertitel})
    return zeilen_setzen(projekt, z)[-1]


def zeile_ton_setzen(projekt: str, line_id: str, tid: str, sprache: str | None = None) -> None:
    """Ton-Objekt an die Zeile hängen. Mit ``sprache`` nur an die Zeile dieser Sprache (de/en mit gleicher line_id)."""
    if not line_id:
        return
    z = zeilen(projekt)
    for e in z:
        if e.get("line_id") == line_id and (not sprache or (e.get("sprache") or "de") == sprache):
            e["ton"] = ton_id(tid)
    d.json_schreiben(_zeilen_pfad(projekt), z)


def zeilen_aus_text(text: str, rolle: str = "") -> list[dict]:
    """Eingefügter Text → Zeilen. Je Zeile „line_id | rolle | text“ oder „rolle: text“ oder nur der Text."""
    out = []
    for z in (text or "").splitlines():
        z = z.strip()
        if not z or z.startswith("#"):
            continue
        teile = [x.strip() for x in z.split("|")]
        if len(teile) >= 3:
            out.append({"line_id": teile[0], "rolle": teile[1], "text": "|".join(teile[2:]).strip()})
        elif len(teile) == 2:
            out.append({"rolle": teile[0], "text": teile[1]})
        elif ":" in z and len(z.split(":", 1)[0]) <= 40:
            r, t = z.split(":", 1)
            out.append({"rolle": r.strip(), "text": t.strip()})
        else:
            out.append({"rolle": rolle, "text": z})
    return out


# ---------------------------------------------------------------------------------------------- Musik
def musik_hochladen(projekt: str, datei, lizenz: str, titel: str = "", stimmung: str = "", bpm: float | None = None,
                    gruppe: str = "", schleife: dict | None = None) -> dict:
    """Musikstück übernehmen (WAV/OGG/MP3/FLAC). ``lizenz`` (Lizenz bzw. Quelle) ist Pflicht. Pegel bleibt original."""
    p = Path(datei)
    if p.suffix.lower() not in AUDIO_ENDUNGEN:
        raise ValueError(f"Keine Tondatei: {p.name}")
    if not str(lizenz or "").strip():
        raise ValueError("Bei Musik ist Lizenz bzw. Quelle Pflicht")
    return anlegen(projekt, titel or p.stem, "musik", bereich="musik", datei=p, lizenz=str(lizenz).strip(),
                   titel=titel or p.stem, stimmung=stimmung, bpm=bpm, gruppe=gruppe,
                   schleife=schleife_normal(schleife), quelle_art="fremd", notiz="hochgeladen")


def schleife_normal(s) -> dict | None:
    """{start_s, ende_s} → zusätzlich Samples (start inklusiv, ende exklusiv) bei 48 kHz."""
    if not isinstance(s, dict) or s.get("start_s") is None:
        return None
    a = max(0.0, float(s["start_s"]))
    e = s.get("ende_s")
    e = None if e in (None, "") else max(a, float(e))
    out = {"start_s": round(a, 4), "ende_s": None if e is None else round(e, 4), "sample_rate_hz": MASTER_RATE,
           "loop_start_sample": int(round(a * MASTER_RATE))}
    if e is not None:
        out["loop_end_sample"] = int(round(e * MASTER_RATE))
    return out


# ---------------------------------------------------------------------------------------------- beilagen/ton.json (3D)
BEILAGE_FORMAT = 1
BEILAGE_ARTEN = ("einmal", "start", "stop")


def beilage_pruefen(daten: dict) -> list[str]:
    """Prüft ``beilagen/ton.json`` (format 1) eines 3D-Modells: Ereignisse mit stabiler id, clip + zeit_s oder zustand,
    knoten (lokaler Pfad), dateien (relative ZIP-Pfade), art einmal|start|stop, loop_id bei Schleifen. Rückgabe: Fehler."""
    f = []
    if not isinstance(daten, dict) or daten.get("format") != BEILAGE_FORMAT:
        return ["format muss 1 sein"]
    ids = set()
    for i, e in enumerate(daten.get("ereignisse") or []):
        wo = f"Ereignis {i + 1}"
        if not isinstance(e, dict):
            f.append(f"{wo}: kein Objekt")
            continue
        if not e.get("id"):
            f.append(f"{wo}: id fehlt")
        elif e["id"] in ids:
            f.append(f"{wo}: id {e['id']} doppelt")
        ids.add(e.get("id"))
        if not e.get("zustand") and (not e.get("clip") or not isinstance(e.get("zeit_s"), (int, float))):
            f.append(f"{wo}: clip + zeit_s oder zustand nötig")
        if e.get("art") not in BEILAGE_ARTEN:
            f.append(f"{wo}: art muss einmal, start oder stop sein")
        if e.get("art") in ("start", "stop") and not e.get("loop_id"):
            f.append(f"{wo}: Schleife ohne loop_id")
        dts = e.get("dateien")
        if not isinstance(dts, list) or not dts or any(not isinstance(x, str) or x.startswith("/") or ".." in x for x in dts):
            f.append(f"{wo}: dateien muss eine Liste relativer Pfade sein")
        for k in ("loop_start_sample", "loop_end_sample"):
            if k in e and (not isinstance(e[k], int) or not e.get("sample_rate_hz")):
                f.append(f"{wo}: {k} braucht ganze Zahl und sample_rate_hz")
    return f


def beilage_schreiben(version_dir, daten: dict) -> Path:
    fehler = beilage_pruefen(daten)
    if fehler:
        raise ValueError("ton.json ungültig: " + "; ".join(fehler))
    return d.json_schreiben(Path(version_dir) / "beilagen" / "ton.json", daten)
