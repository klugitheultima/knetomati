"""Pfade und Einstellungen von Knet-O-MatI (kein Qt)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path


def werkstatt() -> Path:
    """Werkstatt-Wurzel: KNETOMATI_WERKSTATT, sonst KIW, sonst ~/.local/share/knetomati."""
    for name in ("KNETOMATI_WERKSTATT", "KIW"):
        wert = os.environ.get(name)
        if wert:
            return Path(wert).expanduser()
    return Path.home() / ".local" / "share" / "knetomati"


def daten() -> Path:
    return werkstatt() / "daten"


def projekte_dir() -> Path:
    return daten() / "projekte"


def feedback_dir() -> Path:
    return daten() / "feedback"


def jobs_dir() -> Path:
    return daten() / "jobs"


def comfyui_dir() -> Path:
    return werkstatt() / "comfyui"


def blender_bin() -> str:
    wert = os.environ.get("KNETOMATI_BLENDER")
    if wert:
        return wert
    return shutil.which("blender") or ""
