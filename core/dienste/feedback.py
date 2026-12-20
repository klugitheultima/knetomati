"""Lokales Feedback (Ordner feedback_dir(), ohne Netz)."""
from __future__ import annotations

import secrets
from datetime import datetime
from pathlib import Path

from core import pfade
from core.dienste import _datei as d

STATUS = ("neu", "in_bearbeitung", "erledigt")


def _finde(fid: str) -> Path:
    wurzel = pfade.feedback_dir()
    if wurzel.is_dir():
        for p in wurzel.iterdir():
            if p.is_dir() and (p.name == fid or p.name.endswith("_" + fid)):
                return p
    raise FileNotFoundError(f"Feedback nicht gefunden: {fid}")


def senden(art: str, text: str, screenshot_png, protokoll: str) -> str:
    fid = secrets.token_hex(3)
    zeit = datetime.now()
    p = pfade.feedback_dir() / f"{zeit.strftime('%Y%m%d-%H%M%S')}_{fid}"
    p.mkdir(parents=True)
    d.schreiben(p / "text.md", text)
    d.schreiben(p / "protokoll.txt", protokoll or "")
    if screenshot_png:
        d.schreiben(p / "bild.png", screenshot_png)
    d.json_schreiben(p / "meta.json", {"id": fid, "name": p.name, "art": art, "status": "neu",
                                       "erstellt": d.jetzt(), "antwort": "", "bild": bool(screenshot_png)})
    return fid


def liste(status=None) -> list[dict]:
    wurzel = pfade.feedback_dir()
    out = []
    if wurzel.is_dir():
        for p in sorted(wurzel.iterdir(), reverse=True):
            if p.is_dir() and (p / "meta.json").is_file():
                m = d.json_lesen(p / "meta.json")
                if status is None or m.get("status") == status:
                    m["vorschau"] = (p / "text.md").read_text(encoding="utf-8")[:120]
                    out.append(m)
    return out


def holen(feedback_id: str) -> dict:
    p = _finde(feedback_id)
    m = d.json_lesen(p / "meta.json")
    m["text"] = (p / "text.md").read_text(encoding="utf-8")
    pr = p / "protokoll.txt"
    m["protokoll"] = pr.read_text(encoding="utf-8") if pr.is_file() else ""
    m["bild_pfad"] = str(p / "bild.png") if (p / "bild.png").is_file() else None
    return m


def status_setzen(feedback_id: str, status: str, antwort: str = "") -> dict:
    if status not in STATUS:
        raise ValueError(f"Unbekannter Status: {status}")
    p = _finde(feedback_id)
    m = d.json_lesen(p / "meta.json")
    m["status"] = status
    if antwort:
        m["antwort"] = antwort
    m["geaendert"] = d.jetzt()
    d.json_schreiben(p / "meta.json", m)
    return m
