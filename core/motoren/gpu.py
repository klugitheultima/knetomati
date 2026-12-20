"""GPU-Status über nvidia-smi (ohne GUI, nur Standardbibliothek)."""
from __future__ import annotations

import shutil
import subprocess

# Grenze, ab der die GPU als „frei“ gilt: Desktop/Orca belegen ≈ 1,6 GB
FREI_BIS_MB = 3072


def _smi(*args: str, timeout: int = 10) -> str:
    exe = shutil.which("nvidia-smi")
    if not exe:
        raise FileNotFoundError("nvidia-smi nicht gefunden")
    r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "nvidia-smi fehlgeschlagen")
    return r.stdout


def _zahl(text: str) -> int:
    try:
        return int(float(text.strip()))
    except ValueError:
        return 0


def status() -> dict:
    """{belegt_mb, gesamt_mb, prozesse:[{pid,name,mb}], frei:bool}; ohne GPU {"verfuegbar": False}."""
    try:
        zeile = _smi("--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits").strip().splitlines()[0]
        belegt, gesamt = (_zahl(x) for x in zeile.split(","))
        prozesse = []
        try:
            roh = _smi("--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader,nounits")
        except Exception:
            roh = ""
        for z in roh.strip().splitlines():
            teile = [t.strip() for t in z.split(",")]
            if len(teile) >= 3:
                prozesse.append({"pid": _zahl(teile[0]), "name": teile[1], "mb": _zahl(teile[2])})
    except Exception:
        return {"verfuegbar": False}
    return {"verfuegbar": True, "belegt_mb": belegt, "gesamt_mb": gesamt,
            "prozesse": prozesse, "frei": belegt <= FREI_BIS_MB}


def belegt_mb() -> int:
    """Aktuell belegter VRAM in MB (0 ohne GPU)."""
    return status().get("belegt_mb", 0)


def fremde_prozesse(eigene_pids=(), grenze_mb: int = 2048) -> list[dict]:
    """Compute-Prozesse über der Grenze, die nicht zu uns gehören."""
    eigene = set(eigene_pids)
    return [p for p in status().get("prozesse", []) if p["mb"] > grenze_mb and p["pid"] not in eigene]
