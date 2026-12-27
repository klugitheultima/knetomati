"""Nachtbetrieb: alle Arbeit fertig machen, dann den Rechner ausschalten (kein Qt, testbar).

Timos Entscheidung (planung/00_AUFTRAG_UND_ENTSCHEIDUNGEN.md, Punkt 9): immer ausschalten, auch nach Fehlern;
Fehler werden protokolliert; keine Spätestens-Zeit – erst wenn alles fertig ist, wird ausgeschaltet.

* Zustand: ``werkstatt/nachtbetrieb.json`` (übersteht einen Programmneustart, bis der Nachtbetrieb aus ist).
* Wach-Sperren: ``werkstatt/wach/<name>.json`` = {"wer", "seit", "bis" (ISO oder null), "pid" (optional)}.
  Abgelaufene Sperren gelten nicht, Sperren mit pid nur solange der Prozess lebt, ohne „bis“ höchstens 12 h.
* ``pruefen()`` + ``Waechter``: frei erst, wenn Jobs, Freigaben und Sperren zweimal hintereinander leer sind.
* ``rechner_ausschalten()``: systemctl → loginctl → dbus-send, kein sudo. In Testumgebungen nie (``ausschalten_gesperrt``).
  Der Befehl läuft über ``AUSFUEHREN`` (austauschbar für Tests).
* Protokoll: ``werkstatt/logs/nachtbetrieb.log``.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from core import pfade

PRUEF_INTERVALL_S = 30
STABIL_PRUEFUNGEN = 2
COUNTDOWN_S = 120
SPERRE_HOECHSTENS_S = 12 * 3600
AKTIV = ("wartend", "laeuft", "wartet_gpu")

BEFEHLE = [
    ["systemctl", "poweroff"],
    ["loginctl", "poweroff"],
    ["dbus-send", "--system", "--print-reply", "--dest=org.freedesktop.login1", "/org/freedesktop/login1",
     "org.freedesktop.login1.Manager.PowerOff", "boolean:true"],
]

ECHTE_WERKSTATT = Path(__file__).resolve().parents[3] / "werkstatt"


# ---------------------------------------------------------------------------------------------- Hilfen
def jetzt() -> datetime:
    return datetime.now().astimezone()


def _iso(t: datetime) -> str:
    return t.astimezone().isoformat(timespec="seconds")


def _zeit(text) -> datetime | None:
    if not text:
        return None
    try:
        t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.astimezone()            # ohne Zeitzone = Ortszeit


def _schreibe_json(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def protokoll(text: str) -> None:
    """Eine Zeile mit Zeit ins Nachtbetrieb-Protokoll (werkstatt/logs/nachtbetrieb.log)."""
    try:
        d = pfade.werkstatt() / "logs"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "nachtbetrieb.log", "a", encoding="utf-8") as f:
            f.write(f"{_iso(jetzt())}  {text}\n")
    except OSError:
        pass


def protokoll_pfad() -> Path:
    return pfade.werkstatt() / "logs" / "nachtbetrieb.log"


# ---------------------------------------------------------------------------------------------- Zustand
def zustand_pfad() -> Path:
    return pfade.werkstatt() / "nachtbetrieb.json"


def zustand() -> dict:
    try:
        d = json.loads(zustand_pfad().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _speichern(d: dict) -> None:
    try:
        _schreibe_json(zustand_pfad(), d)
    except OSError:
        pass


def ist_an() -> bool:
    return bool(zustand().get("an"))


def setze_an(an: bool, grund: str = "") -> dict:
    d = zustand()
    if bool(d.get("an")) == bool(an):
        return d
    d["an"] = bool(an)
    if an:
        d["nacht"] = {"seit": _iso(jetzt()), "fertig": [], "fehler": []}
        protokoll("Nachtbetrieb eingeschaltet" + (f" ({grund})" if grund else ""))
    else:
        protokoll("Nachtbetrieb ausgeschaltet" + (f" ({grund})" if grund else ""))
    _speichern(d)
    return d


def job_merken(job: dict) -> None:
    """Endstand eines Jobs in die Bilanz der Nacht (nur bei eingeschaltetem Nachtbetrieb, jeder Job einmal)."""
    st = job.get("status")
    if st not in ("fertig", "fehler"):
        return
    d = zustand()
    if not d.get("an"):
        return
    n = d.setdefault("nacht", {"seit": _iso(jetzt()), "fertig": [], "fehler": []})
    jid = str(job.get("id", ""))
    if jid in n.get("fertig", []) or any(f.get("id") == jid for f in n.get("fehler", [])):
        return
    titel = (job.get("daten") or {}).get("modell") or job.get("art", "Auftrag")
    if st == "fertig":
        n.setdefault("fertig", []).append(jid)
    else:
        meldung = str(job.get("meldung", ""))[:300]
        n.setdefault("fehler", []).append({"id": jid, "titel": titel, "meldung": meldung, "zeit": _iso(jetzt())})
        protokoll(f"Fehler in Job {jid} ({titel}): {meldung} – das Ausschalten wird dadurch nicht verhindert")
    _speichern(d)


def pruefung_merken(ergebnis: dict) -> None:
    """Letzte Prüfung der App im Zustand ablegen (für nachtbetrieb_status per MCP)."""
    d = zustand()
    if not d.get("an"):
        return
    d["letzte_pruefung"] = {"zeit": _iso(jetzt()), "frei": ergebnis.get("frei"), "text": ergebnis.get("text"),
                            "jobs": ergebnis.get("jobs"), "freigaben": ergebnis.get("freigaben"),
                            "sperren": [s["wer"] for s in ergebnis.get("sperren", [])]}
    _speichern(d)


def nacht_abschliessen(ausgeschaltet: bool, hinweis: str = "") -> dict:
    """Nachtbetrieb beenden und die Bilanz für die Morgen-Zusammenfassung ablegen. Danach ist der Schalter aus,
    damit der nächste Start nicht gleich wieder ausschaltet."""
    d = zustand()
    n = d.get("nacht") or {}
    d["letzte_nacht"] = {"seit": n.get("seit"), "ende": _iso(jetzt()), "ausgeschaltet": bool(ausgeschaltet),
                         "fertig": len(n.get("fertig", [])), "fehler": n.get("fehler", []), "hinweis": hinweis,
                         "gezeigt": False}
    d["an"] = False
    d.pop("nacht", None)
    d.pop("letzte_pruefung", None)
    _speichern(d)
    return d["letzte_nacht"]


def ausschalten_fehlgeschlagen(text: str) -> None:
    d = zustand()
    if d.get("letzte_nacht"):
        d["letzte_nacht"]["ausgeschaltet"] = False
        d["letzte_nacht"]["hinweis"] = text
        _speichern(d)


def morgen_zusammenfassung(merken: bool = True) -> str | None:
    """„Heute Nacht: X Aufträge fertig, Y Fehler, ausgeschaltet um HH:MM“ – einmal nach der Nacht, dann None."""
    d = zustand()
    ln = d.get("letzte_nacht")
    if not ln or ln.get("gezeigt"):
        return None
    ende = _zeit(ln.get("ende"))
    um = ende.strftime("%H:%M") if ende else "?"
    x, fehler = int(ln.get("fertig", 0)), ln.get("fehler") or []
    y = len(fehler)
    teile = [f"{x} {'Auftrag' if x == 1 else 'Aufträge'} fertig", f"{y} Fehler"]
    if ln.get("ausgeschaltet"):
        teile.append(f"ausgeschaltet um {um}")
    else:
        teile.append(f"nicht ausgeschaltet ({ln.get('hinweis') or 'beendet'}, {um})")
    text = "Heute Nacht: " + ", ".join(teile)
    if fehler:
        text += "\nFehler: " + "; ".join(f"{f.get('titel')}: {f.get('meldung')}"[:120] for f in fehler[:3])
        if y > 3:
            text += f" (+{y - 3})"
    if merken:
        ln["gezeigt"] = True
        _speichern(d)
    return text


# ---------------------------------------------------------------------------------------------- Wach-Sperren
def wach_dir() -> Path:
    return pfade.werkstatt() / "wach"


def _dateiname(wer: str) -> str:
    n = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(wer).strip()).strip("._")
    return (n or "unbekannt")[:80]


def pid_lebt(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True                                      # lebt, gehört nur jemand anderem
    except OSError:
        return False
    stat = Path(f"/proc/{pid}/stat")                     # Zombies zählen als tot
    try:
        return stat.read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return True


def sperre_pruefen(s: dict, jetzt_: datetime | None = None, mtime: float | None = None) -> tuple[bool, str]:
    """(gilt, Grund). Regeln: bis vorbei → nein; pid tot → nein; ohne bis höchstens 12 h ab seit."""
    t = jetzt_ or jetzt()
    bis = _zeit(s.get("bis"))
    if s.get("bis") and bis is None:
        return False, "„bis“ unlesbar"
    if bis is not None and bis <= t:
        return False, "abgelaufen"
    if s.get("pid") not in (None, ""):
        if not pid_lebt(s.get("pid")):
            return False, f"Prozess {s.get('pid')} lebt nicht mehr"
    if bis is None:
        seit = _zeit(s.get("seit"))
        if seit is None and mtime is not None:
            seit = datetime.fromtimestamp(mtime).astimezone()
        if seit is None or t - seit > timedelta(seconds=SPERRE_HOECHSTENS_S):
            return False, "älter als 12 h"
    return True, "gilt"


def alle_sperren(jetzt_: datetime | None = None) -> list[dict]:
    """Alle Dateien in werkstatt/wach/ mit gilt/grund (unlesbare Dateien gelten nicht)."""
    d = wach_dir()
    aus = []
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            s = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(s, dict):
                raise ValueError("kein Objekt")
            mt = p.stat().st_mtime
        except (OSError, ValueError) as e:
            aus.append({"wer": p.stem, "datei": str(p), "gilt": False, "grund": f"unlesbar: {e}"})
            continue
        gilt, grund = sperre_pruefen(s, jetzt_, mt)
        aus.append({**s, "wer": str(s.get("wer") or p.stem), "datei": str(p), "gilt": gilt, "grund": grund})
    return aus


def gueltige_sperren(jetzt_: datetime | None = None) -> list[dict]:
    return [s for s in alle_sperren(jetzt_) if s["gilt"]]


def wach_halten(wer: str, bis=None, pid: int | None = None) -> dict:
    """Sperre setzen: „ich arbeite noch“. ``bis`` = ISO-Zeit, Minuten (Zahl) oder None (dann höchstens 12 h)."""
    if not str(wer or "").strip():
        raise ValueError("„wer“ fehlt")
    t = jetzt()
    if isinstance(bis, (int, float)) and not isinstance(bis, bool):
        bis_t = t + timedelta(minutes=float(bis))
    elif bis:
        bis_t = _zeit(bis)
        if bis_t is None:
            raise ValueError(f"„bis“ ist keine ISO-Zeit: {bis}")
    else:
        bis_t = None
    s = {"wer": str(wer).strip(), "seit": _iso(t), "bis": _iso(bis_t) if bis_t else None}
    if pid:
        s["pid"] = int(pid)
    p = wach_dir() / f"{_dateiname(wer)}.json"
    _schreibe_json(p, s)
    protokoll(f"Wach-Sperre gesetzt: {s['wer']} bis {s['bis'] or '(offen, höchstens 12 h)'}"
              + (f", pid {s['pid']}" if pid else ""))
    gilt, grund = sperre_pruefen(s)
    return {**s, "datei": str(p), "gilt": gilt, "grund": grund}


def wach_freigeben(wer: str) -> bool:
    p = wach_dir() / f"{_dateiname(wer)}.json"
    try:
        p.unlink()
    except FileNotFoundError:
        return False
    protokoll(f"Wach-Sperre freigegeben: {wer}")
    return True


# ---------------------------------------------------------------------------------------------- Prüfen
def aktive_jobs(jobs) -> list[dict]:
    return [j for j in (jobs or []) if j.get("status") in AKTIV]


def wartet_text(n_jobs: int, n_freigaben: int, sperren: list[dict]) -> str:
    teile = []
    if n_jobs:
        teile.append(f"{n_jobs} {'Job' if n_jobs == 1 else 'Jobs'}")
    if n_freigaben:
        teile.append(f"{n_freigaben} {'Freigabe' if n_freigaben == 1 else 'Freigaben'}")
    if sperren:
        namen = ", ".join(s["wer"] for s in sperren[:3]) + (" …" if len(sperren) > 3 else "")
        teile.append(f"{len(sperren)} {'Wach-Sperre' if len(sperren) == 1 else 'Wach-Sperren'} ({namen})")
    return "wartet auf: " + ", ".join(teile) if teile else "alles fertig"


def pruefen(jobs, freigaben, jetzt_: datetime | None = None) -> dict:
    """Ein Prüfschritt. ``jobs`` = Liste der Warteschlange, ``freigaben`` = Anzahl oder Liste abholbarer Freigaben."""
    aktiv = aktive_jobs(jobs)
    n_frei = freigaben if isinstance(freigaben, int) else len(list(freigaben or []))
    sp = gueltige_sperren(jetzt_)
    return {"frei": not aktiv and not n_frei and not sp, "jobs": len(aktiv), "freigaben": n_frei, "sperren": sp,
            "text": wartet_text(len(aktiv), n_frei, sp)}


class Waechter:
    """Zählt aufeinanderfolgende freie Prüfungen; ``bereit`` erst nach ``stabil`` freien Prüfungen hintereinander."""

    def __init__(self, stabil: int = STABIL_PRUEFUNGEN):
        self.stabil = stabil
        self.frei_in_folge = 0

    def schritt(self, ergebnis: dict) -> bool:
        self.frei_in_folge = self.frei_in_folge + 1 if ergebnis.get("frei") else 0
        return self.frei_in_folge >= self.stabil

    def zuruecksetzen(self):
        self.frei_in_folge = 0


# ---------------------------------------------------------------------------------------------- Ausschalten
def _unter_tmp(p: Path) -> bool:
    for t in {"/tmp", tempfile.gettempdir()}:
        try:
            p.relative_to(Path(t).resolve())
            return True
        except ValueError:
            continue
    return False


def ausschalten_gesperrt(umgebung=None) -> str | None:
    """Grund, warum hier nie ausgeschaltet werden darf (Testumgebung), sonst None."""
    env = os.environ if umgebung is None else umgebung
    if str(env.get("KNETOMATI_KEIN_AUSSCHALTEN", "")).strip() not in ("", "0"):
        return "KNETOMATI_KEIN_AUSSCHALTEN ist gesetzt"
    if env.get("QT_QPA_PLATFORM", "").startswith(("offscreen", "minimal")):
        return "ohne Bildschirm (offscreen)"
    if env.get("PYTEST_CURRENT_TEST"):
        return "läuft in einem Test"
    w = env.get("KNETOMATI_WERKSTATT") or env.get("KIW")          # gleiche Reihenfolge wie core.pfade.werkstatt()
    p = Path(w).expanduser().resolve() if w else (Path.home() / ".local" / "share" / "knetomati").resolve()
    if _unter_tmp(p):
        return f"Test-Werkstatt unter /tmp ({p})"
    if p != ECHTE_WERKSTATT.resolve():
        return f"andere Werkstatt als die echte ({p})"
    return None


def _ausfuehren(befehl: list[str]) -> tuple[int, str]:
    try:
        r = subprocess.run(befehl, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        return 127, f"{type(e).__name__}: {e}"
    return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()


AUSFUEHREN = _ausfuehren          # austauschbar: Tests setzen hier eine Attrappe ein


def kann_ausschalten(ausfuehren=None) -> str:
    """logind CanPowerOff (yes / challenge / no / na) – nur fragen, nie ausschalten."""
    rc, aus = (ausfuehren or AUSFUEHREN)(["busctl", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
                                          "org.freedesktop.login1.Manager", "CanPowerOff"])
    if rc == 0:
        m = re.search(r'"(\w+)"', aus)
        return m.group(1) if m else aus
    return f"unbekannt ({aus[:120]})"


def rechner_ausschalten(grund: str, ausfuehren=None, umgebung=None, ohne_sperre: bool = False) -> dict:
    """Schaltet den Rechner aus (ohne sudo). Gesperrt (Testumgebung): nur Protokoll „würde jetzt ausschalten“.
    ``ohne_sperre`` gilt nur zusammen mit einer eigenen Befehls-Attrappe ``ausfuehren`` (Tests des ganzen Ablaufs)."""
    attrappe = ausfuehren is not None and ausfuehren is not _ausfuehren
    gesperrt = None if (ohne_sperre and attrappe) else ausschalten_gesperrt(umgebung)
    if gesperrt:
        protokoll(f"würde jetzt ausschalten (Grund: {grund}) – gesperrt: {gesperrt}")
        return {"ok": False, "gesperrt": gesperrt, "versuche": []}
    run = ausfuehren or AUSFUEHREN
    protokoll(f"Schalte aus (Grund: {grund}); CanPowerOff = {kann_ausschalten(run)}")
    versuche = []
    for b in BEFEHLE:
        rc, aus = run(b)
        versuche.append({"befehl": " ".join(b), "rc": rc, "ausgabe": aus[:500]})
        protokoll(f"  {' '.join(b)} → rc {rc}" + (f": {aus[:500]}" if aus else ""))
        if rc == 0:
            return {"ok": True, "gesperrt": None, "versuche": versuche}
    protokoll("Ausschalten hat mit keinem Befehl geklappt")
    return {"ok": False, "gesperrt": None, "versuche": versuche}


# ---------------------------------------------------------------------------------------------- Status (MCP)
def _jobs_von_platte() -> list[dict]:
    aus = []
    d = pfade.jobs_dir()
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(j, dict) and j.get("status") in AKTIV:
            aus.append({"id": j.get("id"), "art": j.get("art"), "status": j.get("status"),
                        "modell": (j.get("daten") or {}).get("modell")})
    return aus


def _freigaben_von_platte() -> list[dict]:
    try:
        from core.dienste import auftraege, projekte
        aus = []
        for p in projekte.liste():
            for a in auftraege.liste(p["id"], "freigegeben"):
                if a.get("weg") == "ki" and not a.get("geparkt"):          # PK1: Geparktes knetet niemand
                    aus.append({"projekt": p["id"], "auftrag": a.get("id"), "titel": a.get("titel")})
        return aus
    except Exception:  # noqa: BLE001
        return []


def status() -> dict:
    """Gesamtbild für KI-Sitzungen (nachtbetrieb_status): Schalter, letzte Prüfung der App, Sperren, Jobs, Freigaben."""
    d = zustand()
    sp = alle_sperren()
    jobs, freigaben = _jobs_von_platte(), _freigaben_von_platte()
    gilt = [s for s in sp if s["gilt"]]
    return {"an": bool(d.get("an")), "seit": (d.get("nacht") or {}).get("seit"),
            "letzte_pruefung_der_app": d.get("letzte_pruefung"),
            "wartet_auf": wartet_text(len(jobs), len(freigaben), gilt),
            "jobs": jobs, "freigaben": freigaben, "sperren": sp, "wach_ordner": str(wach_dir()),
            "bilanz": {"fertig": len((d.get("nacht") or {}).get("fertig", [])),
                       "fehler": (d.get("nacht") or {}).get("fehler", [])},
            "letzte_nacht": d.get("letzte_nacht"),
            "ausschalten_gesperrt": ausschalten_gesperrt(),
            "hinweis": "Jobs auf der Platte sind nur aktuell, solange Knet-O-MatI läuft. "
                       "Mit wach_halten(wer, bis) hältst du den Rechner wach, mit wach_freigeben(wer) gibst du ihn frei."}
