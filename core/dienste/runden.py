"""Bewertungsrunden (RU1): Urteile, die Timo in „Entscheiden“ bzw. in 3D in einem Rutsch gibt, gehören zusammen.

Timo bewertet oft mehrere Modelle nacheinander und bezieht sich dabei auf andere („wie beim Kleinwagen“). Die
Modellbau-KI soll deshalb erst die ganze Runde lesen, eine Zusammenfassung schreiben und dann bauen.

Speicherung (kein Qt): ``projekte/<id>/runden.jsonl`` – nur anhängen, eine Zeile je Ereignis, unter einer Sperre
(``runden.jsonl.lock``, flock):

* ``{"art": "urteil", "runde": n, "zeit", "urteil": zurueck|neu_kneten|farben|abgenommen|vorab|verworfen, "bereich",
  "modell", "version", "auftrag", "titel"}``
* ``{"art": "aktiv", "runde": n, "zeit"}`` – Lebenszeichen ohne Urteil (Timo schreibt, markiert): verlängert die Runde
* ``{"art": "ende", "runde": n, "zeit", "grund": knopf|zeit, "nachricht": Chat-ID}``

Eine Runde beginnt mit dem ersten Urteil (bzw. „Nachbessern“, kurz bevor dessen Wünsche im Chat stehen) und endet, wenn Timo
„Runde fertig – an die KI“ drückt oder ``PAUSE_S`` lang nichts Neues kam. Beim Ende schreibt das Programm eine
Systemnachricht „🏁 Runde n abgeschlossen: …“ in den Chat (``runde_ende: true``, ``runde_modelle``); sie weckt
``chat_warten`` und steht in ``chat_offen``, bis die KI mit ``antwort_auf`` darauf antwortet – diese Antwort ist der
„📋 Plan zur Runde“. Timos Nachrichten während einer Runde tragen das Feld ``runde``.

Abgelaufene Runden schließt, wer gerade vorbeikommt: die App (Runden-Leiste, alle paar Sekunden) und der
MCP-Server (``chat_offen``, ``chat_warten``, ``runde_lesen``). Der Chat-Schlüssel ``runde:<n>:ende`` verhindert
doppelte Abschlussnachrichten.

RS1 – Plan bestätigen mit Frist: Nach dem Plan wartet die KI auf Timos „✓ passt, los“ (``plan_ok``), höchstens
``PLAN_FRIST_S`` (10 min) ab dem (letzten) Plan; danach darf sie trotzdem starten. Enthält der Plan eine Rückfrage
(``frage: true``), gibt es keine Frist – sie wartet auf Timos Antwort. ``plan_status`` sagt es (App-Hinweis „📋 Plan zur
Runde n wartet auf dich“, MCP ``runde_lesen``/``chat_offen``/``chat_warten``). Ist die Frist um, schreibt, wer gerade
vorbeikommt (``plan_ablauf_pruefen``), einmal „⏱ Plan zur Runde n: keine Rückmeldung – KI startet“ (Schlüssel
``runde:<n>:plan_frist``) – nur kurz nach Fristende, ältere Pläne bekommen die Meldung nicht nachträglich.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from core.dienste import _datei as d

try:                                   # Linux/macOS
    import fcntl
except ImportError:                    # pragma: no cover
    fcntl = None

DATEI = "runden.jsonl"
PAUSE_S = 300                          # so lange ohne neues Urteil/Lebenszeichen: Runde endet von selbst
PLAN_FRIST_S = 600                     # RS1: so lange nach dem Plan auf „✓ passt, los“ warten, dann startet die KI trotzdem
PLAN_MELDUNG_BIS_S = 3600              # RS1: ⏱-Meldung nur bis so lange nach Fristende (alte Pläne nicht nachträglich)
URTEILE = {                            # Code -> (Zeichen, Text in der Liste, Gruppe für die Zählung)
    "zurueck": ("↩", "an die KI zurück", "rueckgabe"),
    "neu_kneten": ("🔁", "neu geknetet", "rueckgabe"),
    "farben": ("🎨", "nur Farben neu", "rueckgabe"),
    "abgenommen": ("✓", "abgenommen", "abnahme"),
    "vorab": ("📦", "vorab geliefert – weiter verbessern", "abnahme"),     # VL1
    "verworfen": ("🗑", "verworfen", "verworfen"),
}
GRUPPEN = (("rueckgabe", "Rückgabe", "Rückgaben"), ("abnahme", "Abnahme", "Abnahmen"),
           ("verworfen", "verworfen", "verworfen"))


# ---------------------------------------------------------------------------------------------- Datei
def _ordner(projekt: str) -> Path:
    from core.dienste import projekte
    return projekte.projekt_pfad(projekt)


def pfad(projekt: str) -> Path:
    return _ordner(projekt) / DATEI


@contextmanager
def _sperre(ordner: Path):
    ordner.mkdir(parents=True, exist_ok=True)
    f = open(ordner / (DATEI + ".lock"), "a+")
    try:
        if fcntl is not None:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            if fcntl is not None:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        finally:
            f.close()


def ereignisse(projekt: str) -> list[dict]:
    """Alle Zeilen von runden.jsonl (kaputte/halbe Zeilen werden übersprungen)."""
    try:
        roh = pfad(projekt).read_text(encoding="utf-8")
    except (OSError, FileNotFoundError):
        return []
    out = []
    for z in roh.splitlines():
        try:
            e = json.loads(z)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("art") and isinstance(e.get("runde"), int):
            out.append(e)
    return out


def _anhaengen(projekt: str, e: dict) -> None:
    p = pfad(projekt)
    with open(p, "ab") as f:
        f.write((json.dumps(e, ensure_ascii=False) + "\n").encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())


def _sek(iso) -> float:
    from core.dienste.chat import _zeitwert
    return _zeitwert(iso)


# ---------------------------------------------------------------------------------------------- Zustand
def runden(projekt: str) -> dict[int, dict]:
    """{nr: {nr, start, letzte, urteile: [...], aktiv: n, ende: Ereignis|None}} aus der Datei."""
    out: dict[int, dict] = {}
    for e in ereignisse(projekt):
        r = out.setdefault(e["runde"], {"nr": e["runde"], "start": e.get("zeit"), "letzte": e.get("zeit"),
                                        "urteile": [], "aktiv": 0, "ende": None})
        if e["art"] == "ende":
            r["ende"] = r["ende"] or e
            continue
        if _sek(e.get("zeit")) >= _sek(r["letzte"]):
            r["letzte"] = e.get("zeit")
        if e["art"] == "urteil":
            r["urteile"].append(e)
        else:
            r["aktiv"] += 1
    return out


def _offene(rs: dict[int, dict]) -> dict | None:
    """Die jüngste nicht abgeschlossene Runde (abgelaufen oder nicht)."""
    offen = [r for r in rs.values() if not r["ende"]]
    return max(offen, key=lambda r: r["nr"]) if offen else None


def _abgelaufen(r: dict, jetzt: float | None = None) -> bool:
    return ((jetzt if jetzt is not None else time.time()) - _sek(r["letzte"])) >= PAUSE_S


def letzte_urteile(r: dict) -> list[dict]:
    """Je Modell das letzte Urteil der Runde (Timo darf es sich anders überlegen), in der Reihenfolge des ersten Urteils."""
    je: dict[tuple, dict] = {}
    reihe: list[tuple] = []
    for u in r.get("urteile") or []:
        k = (u.get("bereich") or "", u.get("modell") or "")
        if k not in je:
            reihe.append(k)
        je[k] = u
    return [je[k] for k in reihe]


def zahlen(r: dict) -> dict:
    """{"rueckgabe": n, "abnahme": n, "verworfen": n} nach dem letzten Urteil je Modell."""
    z = {g: 0 for g, _e, _m in GRUPPEN}
    for u in letzte_urteile(r):
        g = URTEILE.get(u.get("urteil"), ("", "", ""))[2]
        if g:
            z[g] += 1
    return z


def zahlen_text(z: dict) -> str:
    teile = [f"{n} {(ein if n == 1 else mehr)}" for g, ein, mehr in GRUPPEN if (n := z.get(g))]
    return ", ".join(teile) or "noch kein Urteil"


def stand(projekt: str, jetzt: float | None = None) -> dict:
    """Für Leiste und MCP: {"laeuft": bool, "runde", "seit", "letzte", "rest_s", "zahlen", "text", "modelle"}.
    ``laeuft`` ist falsch, sobald die Pause abgelaufen ist – auch wenn noch niemand die Runde abgeschlossen hat."""
    try:
        r = _offene(runden(projekt))
    except FileNotFoundError:
        r = None
    if r is None or _abgelaufen(r, jetzt):
        return {"laeuft": False}
    z = zahlen(r)
    rest = PAUSE_S - ((jetzt if jetzt is not None else time.time()) - _sek(r["letzte"]))
    return {"laeuft": True, "runde": r["nr"], "seit": r["start"], "letzte": r["letzte"], "rest_s": max(0, int(rest)),
            "zahlen": z, "text": zahlen_text(z), "wuensche": len(_wuensche_der_runde(projekt, r["nr"])),
            "modelle": [u.get("modell") for u in letzte_urteile(r)]}


def laufende_nr(projekt: str, jetzt: float | None = None) -> int | None:
    s = stand(projekt, jetzt)
    return s.get("runde") if s.get("laeuft") else None


# ---------------------------------------------------------------------------------------------- Schreiben
def _beitreten(projekt: str, art: str, felder: dict, starten: bool, jetzt: float | None) -> int | None:
    """Unter der Sperre: abgelaufene Runde abschließen, dann der laufenden beitreten (bzw. eine neue starten)."""
    ordner = _ordner(projekt)
    with _sperre(ordner):
        rs = runden(projekt)
        r = _offene(rs)
        zu = None
        if r is not None and _abgelaufen(r, jetzt):
            zu, r = r, None
        if r is None and not starten:
            nr = None
        else:
            nr = r["nr"] if r is not None else max(rs, default=0) + 1
            _anhaengen(projekt, {"art": art, "runde": nr, "zeit": d.jetzt(), **felder})
    if zu is not None:
        _abschliessen(projekt, zu["nr"], "zeit")
    return nr


def urteil(projekt: str, urteil_: str, bereich: str | None, modell: str, version=None, auftrag: str | None = None,
           titel: str = "", jetzt: float | None = None) -> int | None:
    """Timo hat entschieden (abnehmen, zurück an die KI, neu kneten, nur Farben, verwerfen): startet bzw. verlängert
    die Runde. Rückgabe: Rundennummer."""
    if urteil_ not in URTEILE:
        raise ValueError(f"Unbekanntes Urteil: {urteil_}")
    felder = {"urteil": urteil_, "bereich": bereich or "", "modell": modell,
              "version": int(version) if str(version or "").isdigit() else version, "auftrag": auftrag or "",
              "titel": titel or modell}
    return _beitreten(projekt, "urteil", felder, True, jetzt)


def lebenszeichen(projekt: str, starten: bool = False, jetzt: float | None = None) -> int | None:
    """Timo arbeitet noch (Nachricht, Wunsch, Markierung): verlängert eine laufende Runde. ``starten``: ein Wunsch aus
    „Nachbessern“ beginnt auch eine neue. Rückgabe: Rundennummer oder None (keine Runde)."""
    return _beitreten(projekt, "aktiv", {}, starten, jetzt)


def _still(fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 – Runden sind Beiwerk: nie den eigentlichen Vorgang stören
        print(f"Runden: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        return None


def bei_markierung(version_dir) -> None:
    """Aufruf aus versionen.markierung_hinzu: Markieren verlängert eine laufende Runde (startet keine)."""
    def tun():
        from core import pfade
        p = Path(version_dir).resolve()
        wurzel = pfade.projekte_dir().resolve()
        if wurzel not in p.parents:
            return None
        projekt = p.relative_to(wurzel).parts[0]
        return lebenszeichen(projekt) if laufende_nr(projekt) else None
    _still(tun)


# ---------------------------------------------------------------------------------------------- Abschließen
def abschliessen(projekt: str, grund: str = "knopf") -> dict | None:
    """„Runde fertig – an die KI“: die offene Runde abschließen. Rückgabe: die Chat-Nachricht (oder None)."""
    r = _offene(runden(projekt))
    if r is None:
        return None
    return _abschliessen(projekt, r["nr"], grund)


def ablauf_pruefen(projekt: str | None = None, jetzt: float | None = None) -> list[dict]:
    """Abgelaufene Runden abschließen (ein Projekt oder alle). Rückgabe: geschriebene Abschlussnachrichten."""
    if projekt:
        liste = [projekt]
    else:
        from core.dienste import projekte
        liste = [p["id"] for p in projekte.liste()]
    out = []
    for p in liste:
        try:
            r = _offene(runden(p))
        except FileNotFoundError:
            continue
        if r is not None and _abgelaufen(r, jetzt):
            m = _still(lambda p=p, n=r["nr"]: _abschliessen(p, n, "zeit"))
            if m:
                out.append(m)
    return out


def _abschliessen(projekt: str, nr: int, grund: str) -> dict | None:
    from core.dienste import chat
    ordner = _ordner(projekt)
    with _sperre(ordner):
        rs = runden(projekt)
        r = rs.get(nr)
        if r is None or r["ende"]:
            return None
        wuensche = _wuensche_der_runde(projekt, nr)
        geparkt = geparkte_modelle(projekt)                # PK1: Geparktes kommt nicht in die Arbeit der Runde
        text = abschluss_text(r, grund, wuensche, geparkt)
        an_ki = any(u.get("urteil") == "zurueck" and u.get("modell") not in geparkt for u in letzte_urteile(r)) or \
            any(m.get("braucht_antwort") and (m.get("bezug") or {}).get("modell") not in geparkt for m in wuensche)
        modelle = sorted(({u.get("modell") for u in r["urteile"] if u.get("modell")}
                          | {(m.get("bezug") or {}).get("modell") for m in wuensche if (m.get("bezug") or {}).get("modell")})
                         - geparkt)
        m = chat.schreiben(projekt, "system", text, art="status", status="runde_ende", braucht_antwort=an_ki,
                           schluessel=f"runde:{nr}:ende", gelesen=True,
                           extra={"runde": nr, "runde_ende": True, "runde_modelle": modelle})
        _anhaengen(projekt, {"art": "ende", "runde": nr, "zeit": d.jetzt(), "grund": grund,
                             "nachricht": (m or {}).get("id", "")})
    return m


def geparkte_modelle(projekt: str) -> set[str]:
    """PK1: IDs der Modelle, deren führender Auftrag geparkt ist (Timo hat sie zur Seite gelegt)."""
    try:
        from core.dienste import auftraege
        return {m for (_b, m) in auftraege.geparkte_modelle(projekt)}
    except (FileNotFoundError, OSError):
        return set()


GEPARKT_ZEILE = " – 🅿️ geparkt, nicht bearbeiten"


def abschluss_text(r: dict, grund: str, wuensche: list[dict], geparkt: set | None = None) -> str:
    """„🏁 Runde 3 abgeschlossen: 2 Rückgaben, 1 Abnahme“ + je Modell eine Zeile. PK1: Zeilen geparkter Modelle tragen
    „🅿️ geparkt, nicht bearbeiten“; sie wecken die KI nicht."""
    geparkt = geparkt or set()
    z = zahlen(r)
    n_w = len(wuensche)
    kopf = f"🏁 Runde {r['nr']} abgeschlossen: {zahlen_text(z)}" + (f" · {n_w} Wünsche" if n_w > 1 else
                                                                   (" · 1 Wunsch" if n_w == 1 else ""))
    zeilen = [kopf + (" (von Timo beendet)" if grund == "knopf" else f" (nach {PAUSE_S // 60} min Pause)")]
    w_je: dict[str, int] = {}
    for m in wuensche:
        mo = (m.get("bezug") or {}).get("modell") or ""
        w_je[mo] = w_je.get(mo, 0) + 1
    for u in letzte_urteile(r):
        zeichen, wort, _g = URTEILE.get(u.get("urteil"), ("•", u.get("urteil"), ""))
        v = f" v{u['version']}" if u.get("version") not in (None, "") else ""
        n = w_je.pop(u.get("modell") or "", 0)
        zeilen.append(f"{zeichen} {u.get('titel') or u.get('modell')}{v} – {wort}"
                      + (f" ({n} {'Wunsch' if n == 1 else 'Wünsche'})" if n else "")
                      + (GEPARKT_ZEILE if u.get("modell") in geparkt else ""))
    for mo, n in w_je.items():
        if mo:
            zeilen.append(f"• {mo} – {n} {'Wunsch' if n == 1 else 'Wünsche'}" + (GEPARKT_ZEILE if mo in geparkt else ""))
    if any(u.get("urteil") == "zurueck" and u.get("modell") not in geparkt for u in r["urteile"]) or \
            any(m.get("braucht_antwort") and (m.get("bezug") or {}).get("modell") not in geparkt for m in wuensche):
        zeilen.append("KI: erst runde_lesen, dann den Plan zur Runde als Antwort auf diese Nachricht schreiben; danach auf "
                      f"„✓ passt, los“ warten (höchstens {PLAN_FRIST_S // 60} min, runde_lesen → plan.darf_starten).")
    return "\n".join(zeilen)


# ---------------------------------------------------------------------------------------------- Lesen (MCP)
def _wuensche_der_runde(projekt: str, nr: int) -> list[dict]:
    from core.dienste import chat
    return [m for m in chat.alle(projekt) if m.get("runde") == nr and m.get("von") == "timo" and m.get("art") == "wunsch"]


_STOPP = {"modell", "model", "version", "neue", "neuer", "neues", "alte", "alter", "altes", "gross", "grosse", "klein",
          "kleine", "farbe", "farben", "teile", "form", "holz", "metall", "stein", "test", "demo", "variante", "typ",
          "wie", "beim", "bei", "der", "die", "das", "und", "oder", "auch", "mehr", "weniger", "etwas", "ganz",
          "rot", "blau", "gruen", "gelb", "weiss", "schwarz", "grau", "braun", "dunkel", "hell", "lang", "kurz", "breit",
          "hoch", "flach", "rund", "eckig", "mit", "ohne", "fuer", "von", "aus"}
_ENDUNGEN = ("", "e", "n", "en", "s", "es", "er", "ern")


def _norm(t: str) -> str:
    t = str(t or "").lower()
    for k, v in {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}.items():
        t = t.replace(k, v)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def kandidaten(projekt: str) -> list[dict]:
    """Alle Modelle des Projekts mit Namen und Auftragstiteln (für das Titel-Matching)."""
    from core.dienste import auftraege, projekte
    titel: dict[str, set] = {}
    try:
        for a in auftraege.liste(projekt):
            if a.get("modell") and a.get("titel"):
                titel.setdefault(a["modell"], set()).add(str(a["titel"]))
    except (FileNotFoundError, OSError):
        pass
    out = []
    for b in projekte.baum(projekt)["bereiche"]:
        for m in b["modelle"]:
            namen = [m["id"], m.get("name") or ""] + sorted(titel.get(m["id"], ()))
            out.append({"modell": m["id"], "bereich": b["id"], "name": m.get("name") or m["id"],
                        "namen": [n for n in dict.fromkeys(namen) if n], "versionen": m.get("versionen") or []})
    return out


def querbezuege(text: str, kand: list[dict], ohne: str | None = None) -> list[dict]:
    """Welche anderen Modelle nennt ``text``? Ganze Namen/IDs/Auftragstitel (auch gebeugt: „Paletten“, „beim
    Kleinwagen“) und markante Einzelwörter eines Titels (ab 5 Buchstaben, keine Allerweltswörter; auch als Wortende:
    „Holzkiste“ → „kiste“). Rückgabe [{modell, bereich, name, treffer, art: name|wort, version?}], beste zuerst."""
    t = " " + _norm(text) + " "
    if not t.strip():
        return []
    woerter = t.split()
    out = []
    for c in kand:
        if c["modell"] == ohne:
            continue
        best = None
        for n in c["namen"]:
            phr = _norm(n.replace("_", " "))
            if len(phr) < 4:
                continue
            treffer = re.search(r"(?<![a-z0-9])" + re.escape(phr) + r"(?:" + "|".join(e for e in _ENDUNGEN if e)
                                + r")?(?![a-z0-9])", t)
            if treffer:
                best = {"treffer": treffer.group(0).strip(), "art": "name", "_pos": treffer.end()}
                break
        if best is None:
            for n in c["namen"]:
                for tok in _norm(n.replace("_", " ")).split():
                    if len(tok) < 5 or tok in _STOPP or tok.isdigit():
                        continue
                    for i, w in enumerate(woerter):
                        if any(w == tok + e or (len(w) > len(tok) + len(e) + 2 and w.endswith(tok + e)) for e in _ENDUNGEN):
                            best = {"treffer": w, "art": "wort", "_pos": t.find(f" {w} ") + len(w) + 1}
                            break
                    if best:
                        break
                if best:
                    break
        if best is None:
            continue
        nach = t[best.pop("_pos"):]
        v = re.match(r"\s*v\s?(\d+)\b", nach)
        e = {"modell": c["modell"], "bereich": c["bereich"], "name": c["name"], **best}
        if v:
            e["version"] = int(v.group(1))
        out.append(e)
    out.sort(key=lambda e: (e["art"] != "name", e["name"].lower()))
    return out


def lesen(projekt: str, runde: int | None = None, chat_grenze: int = 8) -> dict:
    """Alles zu einer Runde (Standard: die letzte) für die KI: Urteile, Wünsche mit Markierung und Bild, Timos
    sonstige Nachrichten der Runde, erkannte Querbezüge und die letzten Chat-Nachrichten der genannten Modelle."""
    from core.dienste import chat, projekte, versionen
    ablauf_pruefen(projekt)
    rs = runden(projekt)
    if not rs:
        return {"projekt": projekt, "runde": None, "hinweis": "Noch keine Bewertungsrunde in diesem Projekt."}
    nr = int(runde) if runde is not None else max(rs)
    if nr not in rs:
        raise ValueError(f"Runde {nr} gibt es nicht (vorhanden: {', '.join(map(str, sorted(rs)))})")
    r = rs[nr]
    st = stand(projekt)
    laeuft = bool(st.get("laeuft") and st.get("runde") == nr)
    msgs = [chat.mit_pfaden(projekt, m) for m in chat.alle(projekt) if m.get("runde") == nr]
    timo = [m for m in msgs if m.get("von") == "timo"]
    kand = kandidaten(projekt)
    geparkt = geparkte_modelle(projekt)
    titel_von = {c["modell"]: c["name"] for c in kand}
    modelle: dict[str, dict] = {}

    def eintrag(mo: str, bereich: str = "") -> dict:
        return modelle.setdefault(mo, {"modell": mo, "bereich": bereich, "titel": titel_von.get(mo, mo), "urteil": None,
                                       "wuensche": [], "querbezuege": []})

    for u in letzte_urteile(r):
        e = eintrag(u.get("modell") or "", u.get("bereich") or "")
        e["urteil"] = {k: u.get(k) for k in ("urteil", "version", "auftrag", "zeit")}
        e["titel"] = u.get("titel") or e["titel"]
    sonstige, quer = [], []
    for m in timo:
        b = m.get("bezug") or {}
        w = {"id": m["id"], "zeit": m.get("zeit"), "text": m.get("text", ""), "art": m.get("art"),
             "kategorie": m.get("arten") or [], "version": b.get("version"), "auftrag": b.get("auftrag"),
             "bilder_pfade": m.get("bilder_pfade") or [], "braucht_antwort": bool(m.get("braucht_antwort"))}
        if m.get("pose"):
            w["pose"] = m["pose"]
        if m.get("vorbilder_pfade"):                 # BW1: Vorbild-Bilder von Timo (Gestaltungsvorgabe, nie als Textur)
            w["vorbilder_pfade"] = m["vorbilder_pfade"]
            w["vorbild_hinweis"] = m.get("vorbild_hinweis") or chat.VORBILD_HINWEIS
        if b.get("markierung") and b.get("modell") and b.get("version"):
            try:
                vd = projekte.version_pfad(projekt, b.get("bereich") or "", b["modell"], int(b["version"]))
                mk = next((x for x in versionen.markierungen_lesen(vd) if x.get("nr") == int(b["markierung"])), None)
            except (FileNotFoundError, ValueError, OSError):
                mk = None
            w["markierung"] = {"nr": b["markierung"], **({k: mk.get(k) for k in ("text", "punkt", "allgemein", "erledigt",
                                                                                 "zustand", "arten") if k in mk}
                                                          if mk else {})}
        qb = querbezuege(m.get("text", ""), kand, ohne=b.get("modell"))
        if qb:
            w["querbezuege"] = qb
            for q in qb:
                quer.append({"von_modell": b.get("modell") or "", "wunsch_id": m["id"], **q})
        if b.get("modell"):
            e = eintrag(b["modell"], b.get("bereich") or "")
            e["wuensche"].append(w)
            for q in qb:
                if q["modell"] not in [x["modell"] for x in e["querbezuege"]]:
                    e["querbezuege"].append(q)
        else:
            sonstige.append(w)
    genannt = []
    for q in quer:
        if q["modell"] not in genannt:
            genannt.append(q["modell"])
    bezugs_chats = {}
    for mo in genannt:
        letzte = chat.lesen(projekt, filt={"modell": mo}, grenze=chat_grenze)
        bezugs_chats[mo] = [{k: x.get(k) for k in ("id", "zeit", "von", "name", "text", "art", "bezug") if x.get(k) is not None}
                            | ({"bilder_pfade": chat.mit_pfaden(projekt, x).get("bilder_pfade")} if x.get("bilder") else {})
                            for x in letzte]
    ende = r.get("ende") or {}
    out = {"projekt": projekt, "runde": nr, "laeuft": laeuft, "start": r["start"], "letzte": r["letzte"],
           "ende": ende.get("zeit"), "grund": ende.get("grund"), "abschluss_nachricht": ende.get("nachricht") or None,
           "zahlen": zahlen(r), "text": zahlen_text(zahlen(r)),
           "modelle": [m for m in modelle.values() if m["modell"] not in geparkt],
           "nachrichten_ohne_modell": sonstige, "querbezuege": quer, "bezugs_chats": bezugs_chats,
           "runden": sorted(rs)}
    weg = [dict(m, geparkt=True) for m in modelle.values() if m["modell"] in geparkt]
    if weg:                                            # PK1: zur Seite gelegt – nur zur Kenntnis, nicht bearbeiten
        out["geparkt"] = weg
        out["geparkt_hinweis"] = ("Geparkte Modelle (Timo hat sie zur Seite gelegt): nicht bearbeiten, nicht in den Plan "
                                  "aufnehmen – erst, wenn Timo sie zurückholt.")
    if laeuft:
        out["hinweis"] = (f"Die Runde läuft noch (endet spätestens in {st.get('rest_s', 0)} s oder wenn Timo „Runde fertig“ "
                          "drückt). Warte mit chat_warten auf die Abschlussnachricht, bevor du baust.")
    elif out["abschluss_nachricht"]:
        ps = plan_status(projekt, nr)
        out["plan"] = ps
        if ps["status"] == "kein_plan":
            out["hinweis"] = ("Schreib zuerst den Plan zur Runde: chat_schreiben(antwort_auf=[abschluss_nachricht]) mit je "
                              "Modell, was du änderst, und einem Abschnitt „Querbezüge“. Bei Unklarem frage=true. Danach auf "
                              f"Timos „✓ passt, los“ warten (chat_warten), höchstens {PLAN_FRIST_S // 60} min – dann darfst du "
                              "trotzdem starten (plan.darf_starten). Worker-Briefe bekommen die Wünsche der Modelle, auf die "
                              "Timo sich bezieht, mit.")
        else:
            out["hinweis"] = ps["hinweis"] + (" Worker-Briefe bekommen die Wünsche der Modelle, auf die Timo sich bezieht, mit."
                                              if ps["darf_starten"] else "")
    return out


def plan_bestaetigt(projekt: str, nr: int) -> bool:
    """Hat Timo den Plan zur Runde ``nr`` mit „✓ passt, los“ bestätigt?"""
    from core.dienste import chat
    return any(m.get("plan_ok") == nr and m.get("von") == "timo" for m in chat.alle(projekt))


def plan_bestaetigen(projekt: str, plan: dict) -> dict | None:
    """„✓ passt, los“ unter dem Plan zur Runde: kurze Timo-Nachricht als Antwort darauf (weckt die KI)."""
    from core.dienste import chat
    nr = plan.get("plan_runde")
    if not nr or plan_bestaetigt(projekt, nr):
        return None
    return chat.schreiben(projekt, "timo", "✓ passt, los", name="Timo", antwort_auf=[plan["id"]], braucht_antwort=False,
                          schluessel=f"runde:{nr}:plan_ok", extra={"plan_ok": nr, "runde_modelle": plan.get("runde_modelle") or []})


# ---------------------------------------------------------------------------------------------- RS1: Plan-Frist
def _iso(t: float) -> str:
    from datetime import datetime
    return datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds")


def plan_status(projekt: str, nr: int | None = None, jetzt: float | None = None, msgs: list[dict] | None = None) -> dict:
    """Stand des Plans zur Runde ``nr`` (Standard: der jüngste Plan des Projekts) – für App-Hinweis und KI.

    {"runde", "plan": ID|None, "plan_zeit", "status": kein_plan|wartet|rueckfrage|bestaetigt|geantwortet|frist_um,
     "bestaetigt", "frage_offen", "frist": ISO|None, "rest_s", "auto_start", "darf_starten", "hinweis"}.
    Maßgeblich ist der letzte Plan der Runde (ein überarbeiteter Plan startet die Frist neu). ``auto_start``: Frist um,
    ohne „passt, los“ und ohne offene Rückfrage – die KI startet trotzdem. Antwortet Timo mit Text auf den Plan
    (statt „passt, los“), gilt das als Rückmeldung: die KI berücksichtigt sie und darf starten."""
    from core.dienste import chat
    msgs = chat.alle(projekt) if msgs is None else msgs
    t = jetzt if jetzt is not None else time.time()
    plaene = [m for m in msgs if m.get("von") == "ki" and m.get("plan_runde")]
    if nr is None:
        nr = plaene[-1]["plan_runde"] if plaene else None
    plaene = [m for m in plaene if m.get("plan_runde") == nr]
    out = {"runde": nr, "plan": None, "plan_zeit": None, "status": "kein_plan", "bestaetigt": False, "frage_offen": False,
           "frist": None, "rest_s": None, "auto_start": False, "darf_starten": False, "frist_min": PLAN_FRIST_S // 60}
    bestaetigt = nr is not None and any(m.get("plan_ok") == nr and m.get("von") == "timo" for m in msgs)
    out["bestaetigt"] = bestaetigt
    if not plaene:
        out["hinweis"] = "Noch kein Plan zu dieser Runde – erst den Plan schreiben (Antwort auf die Abschlussnachricht)."
        if bestaetigt:
            out.update(status="bestaetigt", darf_starten=True, hinweis="Timo hat bestätigt – du darfst starten.")
        return out
    plan = plaene[-1]
    ids = {p["id"] for p in plaene}
    antwort = any(m.get("von") == "timo" and not m.get("plan_ok") and ids & set(m.get("antwort_auf") or []) for m in msgs)
    start = _sek(plan.get("zeit"))
    frist = start + PLAN_FRIST_S
    out.update(plan=plan["id"], plan_zeit=plan.get("zeit"))
    if bestaetigt:
        out.update(status="bestaetigt", darf_starten=True, hinweis="Timo hat den Plan mit „✓ passt, los“ bestätigt – du darfst starten.")
    elif antwort:
        out.update(status="geantwortet", darf_starten=True,
                   hinweis="Timo hat auf den Plan geantwortet: seine Antwort berücksichtigen (bei größeren Änderungen einen "
                           "neuen Plan als Antwort auf die Abschlussnachricht schreiben), sonst starten.")
    elif plan.get("frage"):
        out.update(status="rueckfrage", frage_offen=True,
                   hinweis="Dein Plan enthält eine Rückfrage: warte auf Timos Antwort (chat_warten), keine Frist.")
    else:
        rest = frist - t
        out.update(frist=_iso(frist), rest_s=max(0, int(rest)))
        if rest > 0:
            out.update(status="wartet",
                       hinweis=f"Plan steht – warte auf Timos „✓ passt, los“ (chat_warten). Ohne Rückmeldung darfst du ab "
                               f"{out['frist']} (in {max(1, round(rest / 60))} min) trotzdem starten.")
        else:
            out.update(status="frist_um", auto_start=True, darf_starten=True,
                       hinweis=f"Keine Rückmeldung von Timo innerhalb von {PLAN_FRIST_S // 60} min – du darfst starten.")
    return out


def plan_ablauf_pruefen(projekt: str | None = None, jetzt: float | None = None) -> list[dict]:
    """Frist um und keine Rückmeldung: einmal „⏱ Plan zur Runde n: keine Rückmeldung – KI startet“ in den Chat schreiben
    (ein Projekt oder alle; nur der jüngste Plan, nur bis ``PLAN_MELDUNG_BIS_S`` nach Fristende). Rückgabe: geschriebene
    Nachrichten."""
    from core.dienste import chat
    if projekt:
        liste = [projekt]
    else:
        from core.dienste import projekte
        liste = [p["id"] for p in projekte.liste()]
    t = jetzt if jetzt is not None else time.time()
    out = []
    for p in liste:
        def tun(p=p):
            msgs = chat.alle(p)
            st = plan_status(p, None, t, msgs)
            if st["status"] != "frist_um" or t - (_sek(st["plan_zeit"]) + PLAN_FRIST_S) > PLAN_MELDUNG_BIS_S:
                return None
            nr = st["runde"]
            plan = next(m for m in msgs if m.get("id") == st["plan"])
            return chat.schreiben(p, "system", f"⏱ Plan zur Runde {nr}: keine Rückmeldung – KI startet", art="status",
                                  status="plan_frist", braucht_antwort=False, schluessel=f"runde:{nr}:plan_frist",
                                  gelesen=False, antwort_auf=[plan["id"]],
                                  extra={"plan_frist": nr, "runde_modelle": plan.get("runde_modelle") or []})
        m = _still(tun)
        if m:
            out.append(m)
    return out
