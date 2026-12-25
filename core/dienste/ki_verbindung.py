"""KI-Verbindung: welche KI-Sitzung ist per MCP da (Herzschlag), wie richtet man sie ein, mit welchem Startauftrag.

Herzschlag: je Sitzung eine Datei ``daten/ki_sitzungen/<slug>.json`` = {name, art, pid, angemeldet, zuletzt, client,
modellbau}. Der MCP-Server legt sie beim ``initialize`` an (``modellbau: false`` – irgendeine Sitzung mit
Knet-O-MatI-Werkzeugen) und ``ki_anmelden`` macht daraus die Modellbau-KI (``modellbau: true``, Name/Art).
Jeder Werkzeugaufruf und ``chat_warten`` (alle ~20 s) frischen ``zuletzt`` auf. Verbunden heißt: der Prozess lebt.
"""
from __future__ import annotations

import json
import os
import shlex
import sys
from datetime import datetime
from pathlib import Path

from core import pfade
from core.dienste import _datei as d

ARTEN = ("claude-code", "codex", "sonstige")
ANZEIGE_ART = {"claude-code": "Claude Code", "codex": "Codex", "sonstige": "KI"}
AKTIV_SEK = 120                  # so lange gilt „gerade aktiv“
VERGESSEN_TAGE = 3               # Dateien toter Sitzungen werden danach aufgeräumt
SERVER_NAME = "knetomati"


def _dir() -> Path:
    return pfade.daten() / "ki_sitzungen"


def art_aus_client(client: str) -> str:
    c = (client or "").lower()
    if "codex" in c:
        return "codex"
    if "claude" in c:
        return "claude-code"
    return "sonstige"


def _datei(pid: int) -> Path:
    return _dir() / f"pid_{int(pid)}.json"


def melden(*, pid: int | None = None, name: str | None = None, art: str | None = None, client: str | None = None,
           modellbau: bool | None = None, wartet: bool | None = None) -> dict:
    """Herzschlag schreiben/aktualisieren (eine Datei je MCP-Server-Prozess)."""
    pid = int(pid or os.getpid())
    p = _datei(pid)
    try:
        s = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {"pid": pid, "seit": d.jetzt()}
    if client is not None:
        s["client"] = client
        s.setdefault("art", art_aus_client(client))
    if art is not None:
        if art not in ARTEN:
            raise ValueError(f"Unbekannte Art: {art} (erlaubt: {', '.join(ARTEN)})")
        s["art"] = art
    if name is not None and str(name).strip():
        s["name"] = str(name).strip()
    if modellbau is not None:
        s["modellbau"] = bool(modellbau)
        if modellbau:
            s["angemeldet"] = d.jetzt()
    if wartet is not None:
        s["wartet"] = bool(wartet)
    s.setdefault("art", "sonstige")
    s.setdefault("name", ANZEIGE_ART.get(s["art"], "KI"))
    s["zuletzt"] = d.jetzt()
    d.json_schreiben(p, s)
    return s


def abmelden(pid: int | None = None) -> None:
    try:
        _datei(int(pid or os.getpid())).unlink()
    except OSError:
        pass


def _lebt(pid) -> bool:
    from core.dienste.nachtbetrieb import pid_lebt
    return pid_lebt(pid)


def sitzungen(aufraeumen: bool = True) -> list[dict]:
    """Alle bekannten Sitzungen, neueste zuerst; mit ``verbunden`` (Prozess lebt) und ``vor_s`` (Sekunden seit zuletzt)."""
    out = []
    wurzel = _dir()
    if not wurzel.is_dir():
        return out
    jetzt = datetime.now().astimezone()
    for p in wurzel.glob("pid_*.json"):
        try:
            s = json.loads(p.read_text(encoding="utf-8"))
            t = datetime.fromisoformat(s.get("zuletzt"))
            t = t if t.tzinfo else t.astimezone()
        except (OSError, ValueError, TypeError):
            continue
        s["vor_s"] = max(0, int((jetzt - t).total_seconds()))
        s["verbunden"] = _lebt(s.get("pid"))
        if aufraeumen and not s["verbunden"] and s["vor_s"] > VERGESSEN_TAGE * 86400:
            try:
                p.unlink()
            except OSError:
                pass
            continue
        out.append(s)
    out.sort(key=lambda s: s["vor_s"])
    return out


def dauer_text(sek: int) -> str:
    if sek < 60:
        return f"{sek} s"
    if sek < 3600:
        return f"{sek // 60} Min."
    if sek < 86400:
        return f"{sek // 3600} Std."
    return f"{sek // 86400} Tg."


def status() -> dict:
    """Was die App anzeigt: {"verbunden": bool, "text": „🟢 … verbunden – zuletzt aktiv vor 10 s“, "sitzung": …, "weitere": n}."""
    alle = sitzungen()
    mb = [s for s in alle if s.get("modellbau")]
    lebend = [s for s in mb if s["verbunden"]]
    andere = [s for s in alle if not s.get("modellbau") and s["verbunden"]]
    if lebend:
        s = lebend[0]
        text = f"🟢 {s.get('name')} verbunden – zuletzt aktiv vor {dauer_text(s['vor_s'])}"
        if s.get("wartet"):
            text += " · wartet auf Nachrichten"
        return {"verbunden": True, "text": text, "kurz": s.get("name", "KI"), "sitzung": s, "weitere": len(andere)}
    text = "⚪ keine KI verbunden – Nachrichten warten"
    if mb:
        text += f" (zuletzt: {mb[0].get('name')} vor {dauer_text(mb[0]['vor_s'])})"
    return {"verbunden": False, "text": text, "kurz": "", "sitzung": mb[0] if mb else None, "weitere": len(andere)}


def hoer_status() -> dict:
    """Für die Chat-Leiste (UI13): hört gerade eine KI zu? {stufe: gruen|gelb|weiss, text, hinweis}.

    gruen = eine angemeldete Modellbau-Sitzung wartet in ``chat_warten``; gelb = angemeldet und verbunden, arbeitet aber
    gerade (wartet nicht); weiss = keine angemeldete Sitzung (auch wenn eine Sitzung nur verbunden ist, ohne ``ki_anmelden``)."""
    alle = sitzungen()
    mb = [x for x in alle if x.get("modellbau") and x["verbunden"]]
    if mb:
        x = next((y for y in mb if y.get("wartet")), mb[0])
        name = x.get("name") or "KI"
        if x.get("wartet"):
            return {"stufe": "gruen", "text": f"{name} hört zu", "hinweis": "Deine Nachricht wird sofort abgeholt."}
        return {"stufe": "gelb", "text": f"{name} arbeitet – zuletzt aktiv vor {dauer_text(x['vor_s'])}",
                "hinweis": "Die KI ist verbunden, wartet aber gerade nicht auf Nachrichten. Sie holt sie ab, sobald sie wieder "
                           "in den Chat schaut (chat_offen/chat_warten)."}
    passiv = [x for x in alle if x["verbunden"] and not x.get("modellbau")]
    hinweis = ("Starte die Modellbau-Session: den Startauftrag im Terminal in Claude Code bzw. Codex einfügen "
               "(⚙ Einstellungen → KI-Verbindung). Die KI meldet sich mit ki_anmelden an und wartet dann mit chat_warten.")
    if passiv:
        hinweis = ("Eine KI-Sitzung ist verbunden, hat sich aber nicht angemeldet und hört nicht zu (ki_anmelden fehlt). "
                   + hinweis)
    return {"stufe": "weiss", "text": "keine KI hört zu – deine Nachricht wartet", "hinweis": hinweis}


# ---------------------------------------------------------------------------------------------- Einrichten
def server_pfad() -> Path:
    return Path(__file__).resolve().parents[2] / "mcp_server.py"


def python_pfad() -> str:
    return sys.executable or "python3"


def befehle(python: str | None = None, server: str | Path | None = None, werkstatt: str | Path | None = None) -> dict:
    """Befehle, mit denen Claude Code bzw. Codex Knet-O-MatI als MCP-Server eintragen (absolute Pfade, fertig gequotet)."""
    py = str(python or python_pfad())
    srv = str(server or server_pfad())
    ws = str(werkstatt or pfade.werkstatt())
    q = shlex.quote
    # Name vor --env: --env nimmt sonst weitere Wörter als Variablen (variadisch)
    claude = f"claude mcp add --scope user {SERVER_NAME} --env KNETOMATI_WERKSTATT={q(ws)} -- {q(py)} {q(srv)}"
    codex = f"codex mcp add {SERVER_NAME} --env KNETOMATI_WERKSTATT={q(ws)} -- {q(py)} {q(srv)}"

    def t(s: str) -> str:
        return json.dumps(s, ensure_ascii=False)
    toml = (f"[mcp_servers.{SERVER_NAME}]\n"
            f"command = {t(py)}\n"
            f"args = [{t(srv)}]\n"
            f"env = {{ KNETOMATI_WERKSTATT = {t(ws)} }}\n"
            "# chat_warten blockiert bis zu einigen Minuten:\n"
            "tool_timeout_sec = 900\n")
    return {"claude": claude, "codex": codex, "codex_toml": toml, "python": py, "server": srv, "werkstatt": ws}


# ---------------------------------------------------------------------------------------------- Startauftrag
STARTAUFTRAG_DATEI = "modellbau_session.md"
BEISPIEL = Path(__file__).resolve().parents[2] / "doku" / "modellbau_session_beispiel.md"


def startauftrag_standard() -> Path:
    """Ohne Einstellung: ``KNETOMATI_STARTAUFTRAG``, sonst ``<werkstatt>/../planung/modellbau_session.md``."""
    env = os.environ.get("KNETOMATI_STARTAUFTRAG")
    if env:
        return Path(env).expanduser()
    return pfade.werkstatt().parent / "planung" / STARTAUFTRAG_DATEI


def startauftrag(pfad: str | Path | None = None) -> dict:
    """Text des Startauftrags: {"text", "pfad", "da": bool, "hinweis"}. Fehlt die Datei, kommt das allgemeine Beispiel."""
    p = Path(pfad).expanduser() if pfad else startauftrag_standard()
    try:
        return {"text": p.read_text(encoding="utf-8"), "pfad": str(p), "da": True, "hinweis": ""}
    except OSError:
        pass
    try:
        beispiel = BEISPIEL.read_text(encoding="utf-8")
    except OSError:
        beispiel = ("Du bist die Modellbau-KI für Knet-O-MatI. Melde dich mit ki_anmelden an, lies offene Nachrichten mit "
                    "chat_offen, arbeite sie ab, antworte mit chat_schreiben und warte dann mit chat_warten auf Neues.")
    return {"text": beispiel, "pfad": str(p), "da": False,
            "hinweis": f"Die Datei {p} fehlt – hier steht ein allgemeiner Beispiel-Startauftrag. Leg die Datei an "
                       "oder wähle eine andere."}
