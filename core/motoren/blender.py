"""Blender headless: Skripte aus werkzeuge/blender/ ausführen (Auftrag: …ERGEBNIS {json} als letzte Zeile)."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
from pathlib import Path

PROG = Path(__file__).resolve().parents[2]
SKRIPTE = PROG / "werkzeuge" / "blender"


class BlenderFehler(RuntimeError):
    pass


def blender_bin() -> str:
    try:
        from core import pfade
        b = pfade.blender_bin()
        if b:
            return b
    except Exception:
        pass
    return os.environ.get("KNETOMATI_BLENDER") or shutil.which("blender") or ""


def ausfuehren(skript: str, *args, timeout=600) -> dict:
    """blender -b --python werkzeuge/blender/<skript> -- args; liefert das JSON der Zeile „ERGEBNIS {…}“."""
    exe = blender_bin()
    if not exe:
        raise BlenderFehler("Blender nicht gefunden (Env KNETOMATI_BLENDER oder PATH).")
    pfad = SKRIPTE / skript
    if not pfad.is_file():
        raise BlenderFehler(f"Blender-Skript fehlt: {pfad}")
    cmd = [exe, "-b", "--factory-startup", "-noaudio", "--python", str(pfad), "--", *[str(a) for a in args]]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         start_new_session=True)
    try:
        ausgabe, _ = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.communicate()
        raise BlenderFehler(f"Blender-Zeitüberschreitung nach {timeout} s ({skript})")
    ergebnis = None
    for zeile in ausgabe.splitlines():
        if zeile.startswith("ERGEBNIS "):
            try:
                ergebnis = json.loads(zeile[len("ERGEBNIS "):])
            except json.JSONDecodeError:
                pass
    if ergebnis is None:
        ende = "\n".join(ausgabe.strip().splitlines()[-15:])
        raise BlenderFehler(f"Blender ({skript}) lieferte kein Ergebnis (Code {p.returncode}):\n{ende}")
    if isinstance(ergebnis, dict) and ergebnis.get("fehler"):
        raise BlenderFehler(f"{skript}: {ergebnis['fehler']}")
    return ergebnis


def vorschau(glb, ziel_prefix, winkel=(30, 150), oben="+Y") -> list[Path]:
    Path(ziel_prefix).parent.mkdir(parents=True, exist_ok=True)
    erg = ausfuehren("vorschau.py", glb, ziel_prefix, ",".join(str(w) for w in winkel), 768, oben)
    return [Path(p) for p in erg["dateien"]]


def reduzieren(glb_ein, glb_aus, ziel_dreiecke, oben="+Y") -> dict:
    Path(glb_aus).parent.mkdir(parents=True, exist_ok=True)
    return ausfuehren("reduzieren.py", glb_ein, glb_aus, int(ziel_dreiecke), oben, timeout=1800)


def anpassen(glb_ein, glb_aus, masse: list[dict], oben="+Y", einheit="m") -> dict:
    Path(glb_aus).parent.mkdir(parents=True, exist_ok=True)
    return ausfuehren("anpassen.py", glb_ein, glb_aus, json.dumps(masse or []), oben, einheit, timeout=1800)


def messen(glb, oben="+Y") -> dict:
    return ausfuehren("messen.py", glb, oben)
