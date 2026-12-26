"""Kleine Helfer: atomares Schreiben, slug(), JSON/TOML, Prüfsummen."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

_UMLAUTE = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "Ä": "ae", "Ö": "oe", "Ü": "ue"}


def slug(text: str) -> str:
    """ID aus Namen: klein, a-z0-9_, Umlaute -> ae/oe/ue/ss."""
    for k, v in _UMLAUTE.items():
        text = text.replace(k, v)
    text = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return text or "unbenannt"


def eindeutig(basis: str, vorhanden) -> str:
    """Hängt _2, _3 … an, bis `vorhanden(kandidat)` falsch ist."""
    kandidat, n = basis, 2
    while vorhanden(kandidat):
        kandidat = f"{basis}_{n}"
        n += 1
    return kandidat


def jetzt() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def schreibschutz_beachten(pfad: Path) -> None:
    """Atomares Ersetzen (os.replace) ginge auch über schreibgeschützte Dateien hinweg. Datendateien abgelegter
    Versionen sind schreibgeschützt (VS1, ``versionsschutz``) – sie werden hier wie bei ``open(…, "w")`` verweigert."""
    if pfad.is_file() and not os.access(pfad, os.W_OK):
        raise PermissionError(f"{pfad.name} ist schreibgeschützt (Datei einer abgelegten Version?) – nicht ersetzt: "
                              f"{pfad}")


def schreiben(pfad: Path, inhalt: str | bytes) -> Path:
    """Atomar schreiben (tmp-Datei + os.replace). Schreibgeschützte Ziele werden nicht ersetzt."""
    pfad = Path(pfad)
    schreibschutz_beachten(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    daten = inhalt.encode("utf-8") if isinstance(inhalt, str) else inhalt
    fd, tmp = tempfile.mkstemp(dir=pfad.parent, prefix=".tmp_", suffix=pfad.suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(daten)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, pfad)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return pfad


def json_schreiben(pfad: Path, obj) -> Path:
    return schreiben(pfad, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def json_lesen(pfad: Path, standard=None):
    try:
        return json.loads(Path(pfad).read_text(encoding="utf-8"))
    except FileNotFoundError:
        if standard is not None:
            return standard
        raise


def sha256_datei(pfad: Path) -> str:
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def kopieren(quelle: Path, ziel: Path) -> Path:
    """Datei atomar kopieren (ohne Rechte zu übernehmen). Schreibgeschützte Ziele werden nicht ersetzt."""
    ziel = Path(ziel)
    schreibschutz_beachten(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ziel.parent, prefix=".tmp_", suffix=ziel.suffix)
    os.close(fd)
    try:
        import shutil
        shutil.copyfile(quelle, tmp)
        os.replace(tmp, ziel)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return ziel


def _toml_wert(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml_wert(x) for x in v) + "]"
    if isinstance(v, dict):                     # Inline-Tabelle (z. B. konventionen.zustaende mit Regeln)
        return "{ " + ", ".join(f"{_toml_schluessel(k)} = {_toml_wert(x)}" for k, x in v.items() if x is not None) + " }"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{s}"'


def _toml_schluessel(k: str) -> str:
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else _toml_wert(k)


def toml_text(d: dict) -> str:
    """Einfache TOML-Ausgabe: Skalare/Listen auf oberster Ebene, Tabellen eine Ebene tief."""
    zeilen = []
    for k, v in d.items():
        if not isinstance(v, dict) and v is not None:
            zeilen.append(f"{_toml_schluessel(k)} = {_toml_wert(v)}")
    for k, v in d.items():
        if isinstance(v, dict):
            if zeilen:
                zeilen.append("")
            zeilen.append(f"[{_toml_schluessel(k)}]")
            for k2, v2 in v.items():
                if v2 is not None:
                    zeilen.append(f"{_toml_schluessel(k2)} = {_toml_wert(v2)}")
    return "\n".join(zeilen) + "\n"
