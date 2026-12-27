"""Werkstatt-Chat: EIN Nachrichtenverlauf je Projekt (plus ein allgemeiner ohne Projekt), wie ein Messenger.

Speicherung (kein Qt, keine Datenbank):

* ``projekte/<id>/chat.jsonl`` bzw. ``daten/chat/chat.jsonl`` (allgemein): eine Nachricht pro Zeile, nur anhängen.
  Geschrieben wird unter einer Sperre (``chat.jsonl.lock``, flock), damit App und MCP-Server gleichzeitig schreiben
  dürfen. Leser brauchen keine Sperre: eine halb geschriebene letzte Zeile wird übersprungen.
* ``chat_bilder/``: Bilder der Nachrichten (Kopien, verkleinert), im Eintrag relativ zum Chat-Ordner.
* ``chat_gelesen.json``: Lesestand von Timo (``bis_nr`` + einzelne ``ids``).
* ``chat_ki_gelesen.json``: was die KI abgeholt hat (``chat_lesen``/``chat_offen``/``chat_warten`` über MCP):
  ``bis_nr``, ``zeit`` und ``ids`` {id: zeit} – getrennt von Timos Lesestand. Daraus zeigt die App unter Timos
  Nachrichten „gesendet“ → „von KI abgeholt“ → „beantwortet“.

Nachricht: ``{nr, id, zeit, von: timo|ki|spiel|system|planer, name, text, bilder: [rel. Pfade], vorbilder: [rel. Pfade,
Teilmenge von bilder: Vorbild-Bilder von Timo, BW1], bezug: {projekt, bereich,
modell, version, auftrag, markierung}, art: nachricht|wunsch|status|notiz, antwort_auf: [ids], frage, braucht_antwort,
arten, pose, status, schluessel, runde, runde_ende, runde_modelle, plan_runde, plan_ok, plan_frist}`` (Rundenfelder: RU1,
core/dienste/runden.py). ``nr`` zählt je Datei hoch und ist der Lesezeiger für ``seit``.
``schluessel`` macht automatische Einträge (Statuswechsel, Übernahme des Auftragsverlaufs) eindeutig – derselbe
Schlüssel wird nie zweimal geschrieben.

``von="planer"`` (CH1): Hinweise der Entwicklungs-Session („Planer“) an die Modellbau-KI. Sie wecken ``warten``, zählen
wie Timos Nachrichten in ``offen()["an_ki"]``, bis eine KI-Nachricht sie per ``antwort_auf`` beantwortet, und haben
denselben Zustellstatus. Schreiben darf so nur lokaler Python-Code (``planer_schreiben`` bzw.
``python -m core.dienste.chat planer <projekt> "<text>"``) – das MCP-Werkzeug ``chat_schreiben`` erlaubt es nicht.

Gespräche und Gesprächspartner (CH1, schwebender Chat):

* ``an``: ``"modellbau"`` (Standard, Feld fehlt) oder ``"planer"`` – an wen sich ein Gespräch richtet. ``offen()["an_ki"]``,
  ``chat_offen`` und ``chat_warten`` der Modellbau-KI sehen nur ``an=modellbau``. Nachrichten von Timo mit ``an=planer``
  stoßen den lokal eingestellten Benachrichtigungsbefehl an (``planer_benachrichtigen``, Einstellung
  ``daten/planer_benachrichtigung.json``, nicht im Repo; Doku: programm/doku/PLANER_BENACHRICHTIGUNG.md). Antworten des
  Planers in so einem Gespräch (``von=planer, an=planer``) richten sich an Timo: sie zählen für ihn als neu und brauchen
  keine Antwort der KI.
* ``gespraech``: ID eines Gesprächsfadens; ``gespraech_art``: ``"frage"`` (❓ Frage/Diskussion – nur antworten, nichts
  bauen) oder ``"umsetzen"`` (🛠 so umsetzen). Antworten mit ``antwort_auf`` übernehmen ``gespraech``, ``an`` und
  ``gespraech_art`` der beantworteten Nachricht, wenn sie selbst keine angeben – so landen Antworten von KI und Planer
  im richtigen Gespräch.
* ``anhaenge``: Kontext-Chips (hineingezogen oder „📎 Aktuelles anhängen“): ``[{art: modell|version|auftrag|rezept|bild|
  datei|wunsch|seite, titel, projekt, bereich, modell, version, auftrag, rezept, markierung, pfad, seite}]``.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from core import pfade
from core.dienste import _datei as d

try:                                   # Linux/macOS; anderswo ohne Dateisperre (dort läuft die App nicht)
    import fcntl
except ImportError:                    # pragma: no cover
    fcntl = None

VON = ("timo", "ki", "spiel", "system", "planer")
AN_KI = ("timo", "planer")             # Absender, deren Nachrichten auf eine Antwort der KI warten (Zustellstatus, offen)
ARTEN = ("nachricht", "wunsch", "status", "notiz")
AN = ("modellbau", "planer")           # CH1: Gesprächspartner (Feld ``an``; fehlt = modellbau)
GESPRAECH_ARTEN = ("frage", "umsetzen")
ANHANG_ARTEN = ("modell", "version", "auftrag", "rezept", "bild", "datei", "wunsch", "seite")
ANHANG_FELDER = ("art", "titel", "projekt", "bereich", "modell", "version", "auftrag", "rezept", "markierung", "pfad", "seite")
FRAGE_HINWEIS = ("❓ Frage/Diskussion: Timo fragt oder will etwas besprechen. Nur antworten (chat_schreiben mit "
                 "antwort_auf), nichts bauen und keine Aufträge ändern – gebaut wird erst, wenn im selben Gespräch eine "
                 "Nachricht mit gespraech_art=umsetzen („🛠 so umsetzen“) kommt.")
PLANER_EINSTELLUNG = "planer_benachrichtigung.json"   # in daten/ (Werkstatt, nicht im Repo)
PLANER_POST = "planer_post"                          # daten/planer_post/<id>.json: Nachricht für den Planer
DATEI = "chat.jsonl"
BILDER = "chat_bilder"
GELESEN = "chat_gelesen.json"
KI_GELESEN = "chat_ki_gelesen.json"
RUNDEN_FELDER = ("runde", "runde_ende", "runde_modelle", "plan_ok", "plan_frist")   # RU1/RS1: Bewertungsrunden (core/dienste/runden.py)
ABHOLEN_HINWEIS_S = 120             # so lange ohne Abholung: Hinweis „Noch nicht abgeholt – läuft die Modellbau-Session?“
BILD_KANTE = 768                       # Bilder werden auf höchstens so viele Pixel verkleinert abgelegt
BILD_ENDUNGEN = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

# Wer schreibt, wenn automatische Einträge entstehen (Statuswechsel …)? Die App: „system“.
# Der MCP-Server setzt beim Start {"von": "ki", "name": …} – Notizen der KI im Verlauf werden dann KI-Nachrichten.
QUELLE: dict = {"von": "system", "name": ""}

STATUS_TEXT = {
    "eingang": "📥 Neuer Auftrag", "freigegeben": "▶ Freigegeben", "in_arbeit": "⚙ In Arbeit",
    "abnahme": "🔍 Liegt zur Abnahme", "bereitgestellt": "📦 Bereitgestellt", "zurueck": "↩ Zurück zur Bearbeitung",
    "verworfen": "🗑 Verworfen", "zusammengefuehrt": "🔗 Zusammengeführt",
    "vorab": "📦 Vorab geliefert – in Arbeit",
}
# Notizen, die das Programm selbst schreibt (kein Inhalt von Timo/KI): stehen nur klein unter dem Statuswechsel
_FLOSKELN = ("in der oberfläche", "in der werkstatt", "in der 3d-ansicht", "automatisch abgeholt", "schnellstart",
             "schnellauftrag", "über mcp freigegeben", "fertig", "farben neu zuordnen", "änderungswünsche")


def kanal(m: dict) -> str:
    """Gesprächspartner einer Nachricht: „planer“ oder „modellbau“ (Feld fehlt = modellbau)."""
    return "planer" if (m or {}).get("an") == "planer" else "modellbau"


def von_timo_seite(m: dict) -> bool:
    """Nachricht „von Timos Seite“ an einen Gesprächspartner (mit Zustellstatus, zählt nie als neu für Timo): Timo selbst
    und Hinweise des Planers an die Modellbau-KI. Antworten des Planers im Planer-Gespräch richten sich dagegen an Timo."""
    von = (m or {}).get("von")
    return von == "timo" or (von == "planer" and kanal(m) == "modellbau")


# ---------------------------------------------------------------------------------------------- Pfade
def chat_dir(projekt: str | None = None) -> Path:
    """Ordner des Chats: der Projektordner, ohne Projekt ``daten/chat``."""
    if projekt:
        from core.dienste import projekte
        return projekte.projekt_pfad(projekt)
    return pfade.daten() / "chat"


def pfad(projekt: str | None = None) -> Path:
    return chat_dir(projekt) / DATEI


def bild_pfad(projekt: str | None, rel: str) -> Path:
    """Absoluter Pfad eines Nachrichtenbildes (``rel`` wie in ``bilder`` gespeichert; absolute Pfade bleiben)."""
    p = Path(rel)
    return p if p.is_absolute() else chat_dir(projekt) / p


def chats() -> list[str | None]:
    """Alle Chats, die es gibt oder geben kann: None (allgemein) und jedes Projekt."""
    from core.dienste import projekte
    return [None] + [p["id"] for p in projekte.liste()]


# ---------------------------------------------------------------------------------------------- Sperre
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


# ---------------------------------------------------------------------------------------------- Lesen (mit Zwischenspeicher)
_cache: dict[str, tuple[int, int, list[dict]]] = {}      # Pfad -> (Bytes gelesen, inode, Nachrichten)


def _zeilen(text: str) -> list[dict]:
    out = []
    for z in text.splitlines():
        z = z.strip()
        if not z:
            continue
        try:
            m = json.loads(z)
        except ValueError:
            continue                    # kaputte/halbe Zeile (Absturz beim Schreiben): überspringen
        if isinstance(m, dict) and m.get("id"):
            out.append(m)
    return out


def alle(projekt: str | None = None) -> list[dict]:
    """Alle Nachrichten in Dateireihenfolge (Kopien). Liest nur neu angehängte Bytes nach."""
    p = pfad(projekt) if projekt is None or _projekt_da(projekt) else None
    if p is None or not p.is_file():
        return []
    schl = str(p)
    try:
        st = p.stat()
    except OSError:
        return []
    alt = _cache.get(schl)
    if alt and alt[1] == st.st_ino and alt[0] <= st.st_size:
        gelesen, _, msgs = alt
        if gelesen < st.st_size:
            with open(p, "rb") as f:
                f.seek(gelesen)
                neu = f.read()
            ende = neu.rfind(b"\n") + 1          # nur vollständige Zeilen übernehmen
            msgs = msgs + _zeilen(neu[:ende].decode("utf-8", "replace"))
            _cache[schl] = (gelesen + ende, st.st_ino, msgs)
    else:
        roh = p.read_bytes()
        ende = roh.rfind(b"\n") + 1
        msgs = _zeilen(roh[:ende].decode("utf-8", "replace"))
        _cache[schl] = (ende, st.st_ino, msgs)
    return [dict(m) for m in _cache[schl][2]]


def _projekt_da(projekt: str) -> bool:
    try:
        chat_dir(projekt)
        return True
    except FileNotFoundError:
        return False


def letzte_nr(projekt: str | None = None) -> int:
    ms = alle(projekt)
    return max((int(m.get("nr") or 0) for m in ms), default=0)


# ---------------------------------------------------------------------------------------------- Schreiben
def _bild_ablegen(ordner: Path, quelle: Path, mid: str, i: int) -> str:
    """Bild verkleinert (PNG/JPEG) nach chat_bilder/ kopieren; Rückgabe relativer Pfad."""
    ziel_dir = ordner / BILDER
    ziel_dir.mkdir(parents=True, exist_ok=True)
    endung = quelle.suffix.lower() if quelle.suffix.lower() in BILD_ENDUNGEN else ".png"
    try:
        from PIL import Image
        with Image.open(quelle) as im:
            im.load()
            if max(im.size) > BILD_KANTE:
                im.thumbnail((BILD_KANTE, BILD_KANTE))
            if endung in (".jpg", ".jpeg"):
                ziel = ziel_dir / f"{mid}_{i}.jpg"
                im.convert("RGB").save(ziel, quality=88)
            else:
                ziel = ziel_dir / f"{mid}_{i}.png"
                im.save(ziel)
    except Exception:  # noqa: BLE001 – kein Pillow/kein Bild: unverändert kopieren
        ziel = ziel_dir / f"{mid}_{i}{endung}"
        shutil.copyfile(quelle, ziel)
    return f"{BILDER}/{ziel.name}"


def _neue_id() -> str:
    return datetime.now().strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(3)


def _nummer(v):
    s = str(v).strip().lower().lstrip("v")
    return int(s) if s.isdigit() else v


def _normal_bezug(projekt: str | None, bezug: dict | None) -> dict:
    b = {}
    for k in ("projekt", "bereich", "modell", "version", "auftrag", "markierung"):
        v = (bezug or {}).get(k)
        if v not in (None, ""):
            b[k] = _nummer(v) if k in ("version", "markierung") else str(v)
    if projekt:
        b["projekt"] = projekt
    return b


def _normal_anhaenge(anhaenge) -> list[dict]:
    """Kontext-Chips säubern: nur bekannte Felder, höchstens 12 (CH1)."""
    out = []
    for a in anhaenge or []:
        if not isinstance(a, dict) or a.get("art") not in ANHANG_ARTEN:
            continue
        c = {k: (_nummer(a[k]) if k in ("version", "markierung") else str(a[k]))
             for k in ANHANG_FELDER if a.get(k) not in (None, "")}
        if c not in out:
            out.append(c)
    return out[:12]


def schreiben(projekt: str | None, von: str, text: str, *, name: str = "", bilder=None, vorbilder=None, bezug: dict | None = None,
              art: str = "nachricht", antwort_auf=None, frage: bool = False, braucht_antwort: bool | None = None,
              arten=None, pose: dict | None = None, status: str | None = None, schluessel: str | None = None,
              zeit: str | None = None, gelesen: bool = False, extra: dict | None = None, an: str | None = None,
              gespraech: str | None = None, gespraech_art: str | None = None, anhaenge=None) -> dict | None:
    """Eine Nachricht anhängen. Rückgabe: die Nachricht – oder None, wenn ``schluessel`` schon vorkommt.

    ``bilder``: Pfade zu Bilddateien; sie werden verkleinert nach ``chat_bilder/`` kopiert (fehlende werden ausgelassen).
    ``vorbilder`` (BW1): Vorbild-Bilder von Timo („so sieht das aus“) – wie ``bilder`` abgelegt (hinter ihnen) und
    zusätzlich in ``vorbilder`` vermerkt, damit App und KI sie vom Bildschirmfoto unterscheiden.
    ``braucht_antwort`` (Standard: Nachrichten von Timo und vom Planer ja, sonst nein): zählt für ``offen()`` als unbeantwortet an die KI.
    ``gelesen``: gleich als gelesen eintragen (z. B. Übernahme alter Verläufe).
    ``extra``: Rundenfelder (RU1, core/dienste/runden.py): runde, runde_ende, runde_modelle, plan_ok.
    CH1: ``an`` (modellbau|planer), ``gespraech`` (Faden-ID), ``gespraech_art`` (frage|umsetzen), ``anhaenge``
    (Kontext-Chips). Mit ``antwort_auf`` und ohne eigene Angabe werden ``an``/``gespraech``/``gespraech_art`` von der
    beantworteten Nachricht übernommen. Eine Nachricht von Timo an den Planer stößt danach dessen Benachrichtigung an.
    Timos Nachrichten bekommen automatisch ``runde``, solange eine Bewertungsrunde läuft (gestartet wird sie von
    „Nachbessern“ bzw. einem Urteil in der App, nicht von einer Chat-Nachricht);
    antwortet die KI auf eine Rundennachricht (``antwort_auf``), wird ihre Nachricht der „Plan zur Runde“ (``plan_runde``)."""
    if von not in VON:
        raise ValueError(f"Unbekannter Absender: {von} (erlaubt: {', '.join(VON)})")
    if art not in ARTEN:
        raise ValueError(f"Unbekannte Art: {art}")
    if an not in (None, "") and an not in AN:
        raise ValueError(f"Unbekannter Gesprächspartner: {an} (erlaubt: {', '.join(AN)})")
    if gespraech_art not in (None, "") and gespraech_art not in GESPRAECH_ARTEN:
        raise ValueError(f"Unbekannte Gesprächsart: {gespraech_art}")
    text = str(text or "").strip()
    if not text and not bilder and not vorbilder:
        raise ValueError("Leere Nachricht")
    ordner = chat_dir(projekt)
    mid = _neue_id()
    m = {"id": mid, "zeit": zeit or d.jetzt(), "von": von, "name": str(name or "").strip(), "text": text, "art": art}
    b = _normal_bezug(projekt, bezug)
    if b:
        m["bezug"] = b
    if antwort_auf:
        m["antwort_auf"] = [str(x) for x in ([antwort_auf] if isinstance(antwort_auf, str) else antwort_auf)]
    if frage:
        m["frage"] = True
    braucht_offen = braucht_antwort is None          # Standard hängt evtl. vom Gespräch ab (Planer-Antwort an Timo)
    if braucht_antwort is None:
        braucht_antwort = von in AN_KI
    if braucht_antwort:
        m["braucht_antwort"] = True
    if an:
        m["an"] = an
    if gespraech:
        m["gespraech"] = str(gespraech)
    if gespraech_art:
        m["gespraech_art"] = gespraech_art
    ah = _normal_anhaenge(anhaenge)
    if ah:
        m["anhaenge"] = ah
    if arten:
        from core.dienste.auftraege import arten_normal
        if arten_normal(arten):
            m["arten"] = arten_normal(arten)
    if isinstance(pose, dict) and pose:
        m["pose"] = {k: v for k, v in pose.items() if k in ("id", "name", "art", "clip", "zeit", "stelle") and v is not None}
    if status:
        m["status"] = status
    if schluessel:
        m["schluessel"] = str(schluessel)
    for k, v in (extra or {}).items():
        if k in RUNDEN_FELDER and v not in (None, "", []):
            m[k] = v
    if projekt and von == "timo" and zeit is None and "runde" not in m and "plan_ok" not in m:
        # RU1: vor der Chat-Sperre (die Runden-Sperre schreibt beim Abschließen selbst in den Chat)
        from core.dienste import runden
        nr = _still(lambda: runden.lebenszeichen(projekt))
        if nr:
            m["runde"] = nr
    with _sperre(ordner):
        vorhanden = alle(projekt)
        if schluessel and any(x.get("schluessel") == schluessel for x in vorhanden):
            return None
        if m.get("antwort_auf"):                   # CH1: Antwort landet im Gespräch der beantworteten Nachricht
            ziel = next((x for x in reversed(vorhanden) if x.get("id") in m["antwort_auf"]), None)
            if ziel is not None:
                for k in ("an", "gespraech", "gespraech_art"):
                    if k not in m and ziel.get(k):
                        m[k] = ziel[k]
        if von == "planer" and kanal(m) == "planer" and braucht_offen:
            m.pop("braucht_antwort", None)         # Planer antwortet Timo: keine Antwort der KI nötig
        if von == "ki" and m.get("antwort_auf"):
            ziel = next((x for x in vorhanden if x.get("id") in m["antwort_auf"] and x.get("runde_ende")), None)
            if ziel is not None:                   # Antwort auf „Runde abgeschlossen“: der Plan zur Runde
                m["plan_runde"] = ziel.get("runde")
                m["runde_modelle"] = ziel.get("runde_modelle") or []
        rel, vrel = [], []
        quellen = [(q, False) for q in bilder or []] + [(q, True) for q in vorbilder or []]
        for i, (q, vorbild) in enumerate(quellen, 1):
            q = Path(str(q)).expanduser()
            if q.is_file():
                try:
                    r = _bild_ablegen(ordner, q, mid, i)
                except OSError:
                    continue
                rel.append(r)
                if vorbild:
                    vrel.append(r)
        if rel:
            m["bilder"] = rel
        if vrel:
            m["vorbilder"] = vrel
        if not m["text"] and not rel:
            raise ValueError("Leere Nachricht (Bilder nicht gefunden)")
        m["nr"] = max((int(x.get("nr") or 0) for x in vorhanden), default=0) + 1
        p = ordner / DATEI
        zeile = (json.dumps(m, ensure_ascii=False) + "\n").encode("utf-8")
        with open(p, "ab") as f:
            if f.tell() > 0:                       # letzte Zeile unvollständig (Absturz)? Erst Zeilenende schreiben
                with open(p, "rb") as r:
                    r.seek(-1, os.SEEK_END)
                    if r.read(1) != b"\n":
                        zeile = b"\n" + zeile
            f.write(zeile)
            f.flush()
            os.fsync(f.fileno())
        if gelesen:
            _gelesen_eintragen(ordner, [mid])
    if von == "timo" and kanal(m) == "planer" and zeit is None:
        _still(lambda: planer_benachrichtigen(projekt, m))
    return dict(m, bilder_pfade=[str(ordner / r) for r in rel]) if rel else m


# ---------------------------------------------------------------------------------------------- Lesestand (Timo)
def _lesestand(ordner: Path) -> dict:
    try:
        s = json.loads((ordner / GELESEN).read_text(encoding="utf-8"))
        return {"bis_nr": int(s.get("bis_nr") or 0), "ids": [str(x) for x in s.get("ids") or []]}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"bis_nr": 0, "ids": []}


def _gelesen_eintragen(ordner: Path, ids: list[str] | None = None, bis_nr: int | None = None) -> None:
    """Aufruf nur unter der Sperre. Hält die Liste klein: alles bis zur ersten Lücke wandert in ``bis_nr``."""
    s = _lesestand(ordner)
    neu = set(s["ids"]) | set(ids or [])
    bis = max(s["bis_nr"], int(bis_nr or 0))
    msgs = _cache_fuer(ordner)
    nr_von = {m["id"]: int(m.get("nr") or 0) for m in msgs}
    for m in sorted(msgs, key=lambda x: int(x.get("nr") or 0)):
        n = int(m.get("nr") or 0)
        if n <= bis:
            continue
        if m["id"] in neu or von_timo_seite(m):
            bis = n
        else:
            break
    neu = sorted(i for i in neu if nr_von.get(i, bis + 1) > bis)
    d.json_schreiben(ordner / GELESEN, {"bis_nr": bis, "ids": neu})


def _cache_fuer(ordner: Path) -> list[dict]:
    p = ordner / DATEI
    if not p.is_file():
        return []
    alle_projekt = None
    try:
        if ordner.resolve() != (pfade.daten() / "chat").resolve():
            alle_projekt = ordner.name
    except OSError:
        pass
    return alle(alle_projekt)


def ist_gelesen(m: dict, stand: dict) -> bool:
    """Für Timo: eigene Nachrichten und Hinweise des Planers an die KI (kein „neu“-Zähler) gelten als gelesen. Antworten
    des Planers im Planer-Gespräch (CH1) sind dagegen für Timo und zählen als neu."""
    return von_timo_seite(m) or int(m.get("nr") or 0) <= stand["bis_nr"] or m.get("id") in stand["ids"]


def lesestand(projekt: str | None = None) -> dict:
    try:
        return _lesestand(chat_dir(projekt))
    except FileNotFoundError:
        return {"bis_nr": 0, "ids": []}


def gelesen_setzen(projekt: str | None = None, ids=None, alle_bis: int | None = None) -> None:
    """Nachrichten als von Timo gelesen markieren: einzelne ``ids`` oder alles bis Nummer ``alle_bis``."""
    ordner = chat_dir(projekt)
    with _sperre(ordner):
        _gelesen_eintragen(ordner, list(ids or []), alle_bis)


# ---------------------------------------------------------------------------------------------- KI-Lesestand (UI13)
def ki_lesestand(projekt: str | None = None) -> dict:
    """Was die KI aus diesem Chat schon bekommen hat: {bis_nr, zeit, ids: {id: zeit}}."""
    try:
        s = json.loads((chat_dir(projekt) / KI_GELESEN).read_text(encoding="utf-8"))
        return {"bis_nr": int(s.get("bis_nr") or 0), "zeit": s.get("zeit") or "",
                "ids": {str(k): str(v) for k, v in (s.get("ids") or {}).items()}}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"bis_nr": 0, "zeit": "", "ids": {}}


def ki_abgeholt_setzen(projekt: str | None, msgs: list[dict], an: str = "modellbau") -> None:
    """Der MCP-Server hat ``msgs`` an die KI ausgeliefert: Nachrichten von Timo (und vom Planer) darunter gelten als
    „von KI abgeholt“. CH1: ``an="planer"`` – die Planer-Benachrichtigung lief: Timos Nachricht an den Planer gilt als
    „an Planer gemeldet“ (der Lesezeiger ``bis_nr`` der KI bleibt dabei unberührt)."""
    msgs = [m for m in msgs or [] if isinstance(m, dict) and m.get("id")]
    if an == "planer":
        msgs = [m for m in msgs if kanal(m) == "planer"]
    if not msgs:
        return
    ordner = chat_dir(projekt)
    jetzt = datetime.now().astimezone().isoformat(timespec="seconds")
    with _sperre(ordner):
        s = ki_lesestand(projekt)
        for m in msgs:
            if von_timo_seite(m) and kanal(m) == an:
                s["ids"].setdefault(str(m["id"]), jetzt)
        if an == "modellbau":
            s["bis_nr"] = max(s["bis_nr"], max(int(m.get("nr") or 0) for m in msgs))
        s["zeit"] = jetzt
        if len(s["ids"]) > 2000:                      # klein halten: die ältesten fallen weg (bis_nr bleibt)
            s["ids"] = dict(sorted(s["ids"].items(), key=lambda kv: kv[1])[-2000:])
        tmp = ordner / (KI_GELESEN + ".tmp")
        tmp.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, ordner / KI_GELESEN)


def zustellung(m: dict, ki_stand: dict, beantwortet: set) -> str:
    """Zustellstatus einer Nachricht von Timo oder vom Planer: „beantwortet“ (KI-Nachricht mit antwort_auf), „abgeholt“
    (an die KI ausgeliefert) oder „gesendet“. Andere Absender: „“."""
    if not von_timo_seite(m):
        return ""
    if m.get("id") in beantwortet:
        return "beantwortet"
    if m.get("id") in ki_stand.get("ids", {}):
        return "abgeholt"
    return "gesendet"


def beantwortete_ids(projekt: str | None = None) -> set:
    """IDs, auf die eine KI- oder Spiel-Nachricht (CH1: oder eine Antwort des Planers im Planer-Gespräch) mit
    ``antwort_auf`` antwortet."""
    out = set()
    for m in alle(projekt):
        if m.get("von") in ("ki", "spiel") or (m.get("von") == "planer" and kanal(m) == "planer"):
            a = m.get("antwort_auf") or []
            out.update([a] if isinstance(a, str) else a)
    return out


def ungelesen(projekt: str | None = None, filt: dict | None = None) -> int:
    """Nachrichten an Timo (von KI, Spiel, System), die er noch nicht gesehen hat."""
    stand = lesestand(projekt)
    return sum(1 for m in lesen(projekt, filt=filt) if not ist_gelesen(m, stand))


# ---------------------------------------------------------------------------------------------- Abfragen
def passt(m: dict, filt: dict | None) -> bool:
    """Filter: {modell, bereich, auftrag, von, art, gespraech, an}. Leere Werte zählen nicht."""
    if not filt:
        return True
    b = m.get("bezug") or {}
    for k in ("modell", "bereich", "auftrag"):
        if filt.get(k) and b.get(k) != filt[k]:
            if k == "modell" and filt[k] in (m.get("runde_modelle") or []):
                continue                           # RU1: Rundenabschluss und Plan stehen bei jedem Modell der Runde
            return False
    if filt.get("von"):
        vs = [filt["von"]] if isinstance(filt["von"], str) else list(filt["von"])
        if m.get("von") not in vs:
            return False
    if filt.get("art") and m.get("art") != filt["art"]:
        return False
    if filt.get("gespraech") and m.get("gespraech") != filt["gespraech"]:
        return False
    if filt.get("an") and kanal(m) != filt["an"]:
        return False
    return True


def lesen(projekt: str | None = None, seit=None, filt: dict | None = None, grenze: int | None = None,
          sortiert: bool = True) -> list[dict]:
    """Nachrichten eines Chats; ``seit`` = Nummer (nur neuere) oder ISO-Zeit; ``grenze`` = nur die letzten n.
    Sortiert nach Zeit (übernommene alte Verläufe stehen damit an ihrer Stelle), bei gleicher Zeit nach Nummer."""
    ms = alle(projekt)
    if seit not in (None, ""):
        if isinstance(seit, (int, float)) or str(seit).isdigit():
            ms = [m for m in ms if int(m.get("nr") or 0) > int(seit)]
        else:
            ms = [m for m in ms if str(m.get("zeit", "")) > str(seit)]
    ms = [m for m in ms if passt(m, filt)]
    if sortiert:
        ms.sort(key=lambda m: (_zeitwert(m.get("zeit")), int(m.get("nr") or 0)))
    if grenze:
        ms = ms[-int(grenze):]
    return ms


def _zeitwert(z) -> float:
    try:
        t = datetime.fromisoformat(str(z))
        return (t if t.tzinfo else t.astimezone()).timestamp()
    except (TypeError, ValueError):
        return 0.0


def offen(projekt: str | None = None, filt: dict | None = None) -> dict:
    """{"an_ki": Timo- und Planer-Nachrichten an die Modellbau-KI ohne Antwort (dazu RU1: „Runde abgeschlossen“ mit
    Rückgaben an die KI; CH1: Nachrichten an den Planer, ``an=planer``, nie),
    "fragen_an_timo": Rückfragen der KI ohne Antwort von Timo}.

    Beantwortet ist eine Timo-Nachricht, wenn eine spätere KI-Nachricht sie in ``antwort_auf`` nennt oder ihre
    3D-Markierung (bezug.version + bezug.markierung) erledigt ist. Eine KI-Frage (``frage: true``) ist beantwortet,
    wenn eine Timo-Nachricht sie in ``antwort_auf`` nennt."""
    ms = lesen(projekt, filt=filt)
    beantwortet_ki = {x for m in ms if m.get("von") == "ki" for x in m.get("antwort_auf") or []}
    beantwortet_timo = {x for m in ms if m.get("von") == "timo" for x in m.get("antwort_auf") or []}
    an_ki = [m for m in ms if (von_timo_seite(m) or m.get("runde_ende")) and m.get("braucht_antwort")
             and kanal(m) == "modellbau" and m["id"] not in beantwortet_ki and not _markierung_erledigt(projekt, m)]
    fragen = [m for m in ms if m.get("von") == "ki" and m.get("frage") and m["id"] not in beantwortet_timo]
    return {"an_ki": an_ki, "fragen_an_timo": fragen}


def offen_planer(projekt: str | None = None) -> list[dict]:
    """CH1: Nachrichten von Timo an den Planer, auf die der Planer noch nicht (per ``antwort_auf``) geantwortet hat."""
    ms = lesen(projekt)
    beantwortet = {x for m in ms if m.get("von") == "planer" and kanal(m) == "planer" for x in m.get("antwort_auf") or []}
    return [m for m in ms if m.get("von") == "timo" and kanal(m) == "planer" and m.get("braucht_antwort")
            and m["id"] not in beantwortet]


def finde_nachricht(mid: str, projekt: str | None = "") -> tuple[str | None, dict] | None:
    """(Projekt, Nachricht) zur ID – zuerst im angegebenen Chat, dann in allen. None, wenn es sie nicht gibt."""
    reihe = [projekt or None] if projekt != "" else []
    reihe += [p for p in chats() if p not in reihe]
    for p in reihe:
        try:
            m = next((x for x in alle(p) if x.get("id") == mid), None)
        except (FileNotFoundError, OSError):
            m = None
        if m is not None:
            return p, m
    return None


def gespraeche(projekt: str | None = None) -> list[dict]:
    """CH1: Gesprächsfäden eines Chats, neueste zuerst: {id, an, art (letzte gespraech_art von Timo), titel (erste
    Nachricht von Timo), n, zeit (letzte Nachricht)}."""
    out: dict[str, dict] = {}
    for m in lesen(projekt):
        g = m.get("gespraech")
        if not g:
            continue
        e = out.setdefault(g, {"id": g, "an": kanal(m), "art": m.get("gespraech_art") or "frage", "titel": "", "n": 0,
                               "zeit": ""})
        e["n"] += 1
        e["zeit"] = m.get("zeit", "") or e["zeit"]
        if m.get("von") == "timo":
            if not e["titel"]:
                e["titel"] = (m.get("text") or "").strip().split("\n")[0][:60]
            if m.get("gespraech_art"):
                e["art"] = m["gespraech_art"]
            e["an"] = kanal(m)
    return sorted(out.values(), key=lambda e: _zeitwert(e["zeit"]), reverse=True)


def neue_gespraech_id() -> str:
    return "g" + _neue_id()


def _markierung_erledigt(projekt: str | None, m: dict) -> bool:
    b = m.get("bezug") or {}
    if not (projekt and b.get("bereich") and b.get("modell") and b.get("version") and b.get("markierung")):
        return False
    try:
        from core.dienste import projekte, versionen
        vd = projekte.version_pfad(projekt, b["bereich"], b["modell"], int(b["version"]))
        return any(x.get("nr") == int(b["markierung"]) and x.get("erledigt") for x in versionen.markierungen_lesen(vd))
    except (FileNotFoundError, ValueError, OSError):
        return False


VORBILD_ETIKETT = "Vorbild von Timo"
VORBILD_HINWEIS = ("Vorbild von Timo: Gestaltungsvorgabe („so soll es aussehen“) – das Modell orientiert sich daran. "
                   "Fremde Bilder nur als Referenz, nie als Textur übernehmen (Lizenz).")


def ist_vorbild(m: dict, rel: str) -> bool:
    """Ist das Bild ``rel`` der Nachricht ein Vorbild-Bild von Timo (BW1) – und nicht das Bildschirmfoto der Stelle?"""
    return rel in (m.get("vorbilder") or [])


def mit_pfaden(projekt: str | None, m: dict) -> dict:
    """Nachricht mit absoluten Bildpfaden (für MCP). Vorbild-Bilder (BW1) stehen zusätzlich in ``vorbilder_pfade`` und
    ``bilder_info`` (je Bild ``vorbild: true|false`` und Etikett) samt ``vorbild_hinweis``."""
    if m.get("bilder"):
        m = dict(m, bilder_pfade=[str(bild_pfad(projekt, b)) for b in m["bilder"]])
        if m.get("vorbilder"):
            info = [{"pfad": p, "vorbild": ist_vorbild(m, b),
                     "etikett": VORBILD_ETIKETT if ist_vorbild(m, b) else "Bildschirmfoto/Anhang"}
                    for b, p in zip(m["bilder"], m["bilder_pfade"])]
            m = dict(m, bilder_info=info, vorbilder_pfade=[i["pfad"] for i in info if i["vorbild"]],
                     vorbild_hinweis=VORBILD_HINWEIS)
    if projekt and "projekt" not in m:
        m = dict(m, projekt=projekt)
    return m


def warten(projekte_: list | None = None, timeout: float = 50.0, seit: dict | None = None, nicht_von=("ki",),
           schlaf: float = 0.5, herzschlag=None, pruefen=None, pruefen_s: float = 10.0, an: str | None = "modellbau") -> dict:
    """Blockiert, bis in einem der Chats eine neue Nachricht (nicht von ``nicht_von``) steht, höchstens ``timeout`` s.

    Kein Dauerlesen: geprüft wird alle ``schlaf`` s nur Größe/Zeitstempel der Dateien (os.stat); gelesen wird erst,
    wenn sich etwas geändert hat. ``seit`` = {projekt_oder_"": nr}; ohne Angabe gilt der Stand beim Aufruf.
    ``herzschlag``: Funktion, die währenddessen etwa alle 20 s aufgerufen wird (KI bleibt „verbunden“).
    ``pruefen``: Funktion, die etwa alle ``pruefen_s`` s läuft (RU1: abgelaufene Bewertungsrunden abschließen – die
    Abschlussnachricht weckt dann dieses Warten).
    ``an`` (CH1): nur Nachrichten dieses Gesprächspartners wecken – Standard ``"modellbau"`` (das Warten der Modellbau-KI:
    alles außer dem Planer-Gespräch); None = alle.
    Rückgabe {"neu": [Nachrichten mit projekt], "stand": {projekt: nr}, "timeout": bool}."""
    liste = list(projekte_) if projekte_ else chats()
    schl = lambda p: p or ""  # noqa: E731
    stand = {schl(p): int((seit or {}).get(schl(p), letzte_nr(p))) for p in liste}

    def signatur():
        out = {}
        for p in liste:
            try:
                st = pfad(p).stat()
                out[schl(p)] = (st.st_size, st.st_mtime_ns)
            except (OSError, FileNotFoundError):
                out[schl(p)] = None
        return out

    ende = time.monotonic() + max(0.0, float(timeout))
    letzte_sig = None
    letzter_puls = letzte_pruefung = time.monotonic()
    while True:
        if pruefen and time.monotonic() - letzte_pruefung >= pruefen_s:
            letzte_pruefung = time.monotonic()
            _still(pruefen)
        sig = signatur()
        if sig != letzte_sig:
            letzte_sig = sig
            neu = []
            for p in liste:
                for m in lesen(p, seit=stand[schl(p)], sortiert=False):
                    if m.get("von") not in (nicht_von or ()) and (not an or kanal(m) == an):
                        neu.append(mit_pfaden(p, m))
            if neu:
                for p in liste:
                    stand[schl(p)] = max([stand[schl(p)]] + [int(m.get("nr") or 0) for m in alle(p)])
                return {"neu": neu, "stand": stand, "timeout": False}
        if time.monotonic() >= ende:
            return {"neu": [], "stand": stand, "timeout": True}
        if herzschlag and time.monotonic() - letzter_puls > 20:
            letzter_puls = time.monotonic()
            try:
                herzschlag()
            except Exception:  # noqa: BLE001
                pass
        time.sleep(min(schlaf, max(0.01, ende - time.monotonic())))


# ---------------------------------------------------------------------------------------------- Automatische Einträge
def _still(fn):
    """Chat-Einträge sind Beiwerk: ein Fehler darf den eigentlichen Vorgang (Status setzen …) nie stören."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        print(f"Chat: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        return None


# Notizen des Programms (kein Wunsch von Timo), auch beim Status „zurück“: bleiben Systemnachrichten mit Text
_PROGRAMM = ("abnahme von", "fehler", "kneten (", "version v", "lieferung", "modell „", "aus dem papierkorb")
_KI_NOTIZ = ("ki arbeitet daran",)
_KATEGORIE = {"form / 3d": "form", "oberfläche & farbe": "oberflaeche", "teile": "teile", "detailgrad": "detailgrad"}


def wuensche_zerlegen(notiz: str) -> list[tuple[str, list[str]]]:
    """„1) [Form / 3D] Dach flacher; 2) (allgemein, ohne Stelle) Farbe heller“ → [(Text, Arten), …] – so standen
    mehrere Wünsche bisher in EINER Verlaufsnotiz. Ohne Nummerierung: ein Wunsch."""
    import re
    teile = re.split(r"(?:^|;\s+)\d+\)\s+", notiz.strip())
    teile = [t.strip().rstrip(";").strip() for t in teile if t.strip()]
    if not re.match(r"^\d+\)\s+", notiz.strip()) or not teile:
        teile = [notiz.strip()]
    out = []
    for t in teile:
        arten = []
        m = re.match(r"^\[([^\]]+)\]\s*", t)
        if m:
            arten = [_KATEGORIE[x.strip().lower()] for x in m.group(1).split(",") if x.strip().lower() in _KATEGORIE]
            if arten:
                t = t[m.end():]
        out.append((t.strip(), arten))
    return out


def _hat_schluessel(projekt: str | None, basis: str) -> bool:
    return any(m.get("schluessel") == basis or str(m.get("schluessel", "")).startswith(basis + ":") for m in alle(projekt))


def _ist_floskel(notiz: str) -> bool:
    n = (notiz or "").strip().lower()
    return not n or n.startswith(_FLOSKELN)


def _auftrag_bezug(a: dict) -> dict:
    return {"bereich": a.get("bereich") or None, "modell": a.get("modell") or None, "auftrag": a.get("id")}


def _neueste_version(projekt: str, a: dict):
    """(Nummer, Vorschaubild) der neuesten Version des Auftragsmodells, sonst (None, None)."""
    try:
        from core.dienste import projekte
        md = projekte.modell_pfad(projekt, a.get("bereich", ""), a.get("modell", ""))
    except (FileNotFoundError, ValueError, OSError):
        return None, None
    vs = projekte.versionen_liste(md)
    if not vs:
        return None, None
    n = vs[-1]
    return n, vorschaubild(md / "versionen" / f"v{n}")


def vorschaubild(vd: Path) -> Path | None:
    """Erstes Vorschaubild einer Version (vorschau/*.png, Zustandsbilder zuletzt)."""
    v = Path(vd) / "vorschau"
    if not v.is_dir():
        return None
    bilder = sorted((p for p in v.iterdir() if p.suffix.lower() in BILD_ENDUNGEN), key=lambda p: (p.name.startswith("zustand"), p.name))
    return bilder[0] if bilder else None


def _kuerzlich_wuensche(projekt: str, a: dict, sek: int = 180) -> int:
    grenze = time.time() - sek
    return sum(1 for m in lesen(projekt, filt={"modell": a.get("modell")}, sortiert=False)
               if m.get("art") == "wunsch" and m.get("von") == "timo" and _zeitwert(m.get("zeit")) >= grenze)


def status_nachricht(projekt: str, a: dict, eintrag: dict, index: int, *, quelle: dict | None = None,
                     uebernahme: bool = False) -> dict | None:
    """Ein Eintrag im Verlauf eines Auftrags (Statuswechsel) als Chat-Nachricht. Schlüssel ``verlauf:<auftrag>:<index>``:
    Live-Eintrag und spätere Übernahme ergeben nie zwei Nachrichten."""
    quelle = quelle or QUELLE
    schl = f"verlauf:{a.get('id')}:{index}"
    if uebernahme and _hat_schluessel(projekt, schl):
        return None
    status = eintrag.get("status", "")
    notiz = str(eintrag.get("notiz") or "").strip()
    bezug = _auftrag_bezug(a)
    titel = a.get("titel") or a.get("id")
    if eintrag.get("parken") in ("geparkt", "ausgeparkt"):
        # PK1: Timo hat den Auftrag geparkt bzw. wieder aufgenommen – Statuszeile, keine Arbeit für die KI
        if eintrag["parken"] == "geparkt":
            grund = notiz[len("Geparkt"):].lstrip(" –") if notiz.startswith("Geparkt") else notiz
            text = f"🅿️ Geparkt – {titel}" + (f"\n{grund}" if grund else "") + \
                "\nNicht bearbeiten, bis Timo es zurückholt."
        else:
            text = f"▶ Wieder aufgenommen – {titel}"
        return schreiben(projekt, "system", text, bezug=bezug, art="status", status=eintrag["parken"],
                         braucht_antwort=False, schluessel=schl, zeit=eintrag.get("zeit") if uebernahme else None)
    if eintrag.get("hinweis"):
        # Notiz OHNE Statuswechsel (auftraege.hinweis_anhaengen, z. B. „… ist hier zusammengeführt“): „status“ ist dort
        # nur der damals aktuelle Status – kein neues „zurück“, kein Wunsch von Timo, keine offene Frage.
        if not notiz:
            return None
        von, name = ("ki", quelle.get("name") or "KI") if quelle.get("von") == "ki" else ("system", "")
        return schreiben(projekt, von, f"📝 Hinweis – {titel}\n{notiz}", name=name, bezug=bezug, art="notiz",
                         braucht_antwort=False, schluessel=schl, zeit=eintrag.get("zeit") if uebernahme else None)
    kopf = f"{STATUS_TEXT.get(status, status)} – {titel}"
    bilder, von, name, art, braucht = [], "system", "", "status", False
    if status == "abnahme" and not uebernahme:
        n, bild = _neueste_version(projekt, a)
        if n is not None:
            bezug["version"] = n
            kopf = f"🔍 v{n} liegt zur Abnahme – {titel}"
            if bild:
                bilder = [bild]
    if status == "vorab" and notiz.startswith("Vorab-Lieferung"):
        # VL1: Timo hat vorab geliefert – das Spiel hat eine vorläufige Fassung, die Arbeit am Modell geht weiter
        n = a.get("vorab_version")
        vtext = f"v{n} " if n else ""
        weiter = ("Timos Wünsche zur Weiterarbeit folgen." if a.get("vorab_wuensche")
                  else "Die Arbeit ruht, bis Timo Wünsche schickt.")
        text = f"📦 {vtext}vorab geliefert – {titel}\nVorläufige Fassung fürs Spiel; das Modell bleibt in Arbeit. {weiter}"
        if n:
            bezug["version"] = n
        return schreiben(projekt, "system", text, bezug=bezug, art="status", status=status, braucht_antwort=False,
                         schluessel=schl, zeit=eintrag.get("zeit") if uebernahme else None)
    text = kopf
    klein = notiz.lower()
    if eintrag.get("arten"):
        from core.dienste.auftraege import arten_normal
        arten = arten_normal(eintrag["arten"])
    else:
        arten = None
    zeit = eintrag.get("zeit") if uebernahme else None
    if notiz:
        if (quelle.get("von") == "ki" or klein.startswith(_KI_NOTIZ)) and not _ist_floskel(notiz):
            von, name, art, text = "ki", quelle.get("name") or (a.get("bearbeitung") or {}).get("wer") or "KI", "notiz", \
                f"{notiz}\n\n({kopf})"
        elif status in ("zurueck", "vorab") and not _ist_floskel(notiz) and not klein.startswith(_PROGRAMM):
            if not uebernahme and _kuerzlich_wuensche(projekt, a):
                text = (f"📦 Neue Wünsche zur Vorab-Fassung an die KI – {titel} (Wünsche siehe oben)" if status == "vorab"
                        else f"↩ Zurück an die KI – {titel} (Wünsche siehe oben)")
            else:
                # Timos Wünsche: je Wunsch eine Nachricht (früher stand alles in einer Notiz)
                stuecke = wuensche_zerlegen(notiz) if uebernahme else [(notiz, [])]
                erste = None
                for k, (t, ar) in enumerate(stuecke):
                    m = schreiben(projekt, "timo", t or notiz, name="Timo", bezug=bezug, art="wunsch", status=status,
                                  arten=ar or arten, braucht_antwort=not uebernahme,
                                  schluessel=schl if k == 0 else f"{schl}:{k}", zeit=zeit)
                    erste = erste or m
                return erste
        elif status in ("in_arbeit",) and not uebernahme and _kuerzlich_wuensche(projekt, a):
            pass
        elif not _ist_floskel(notiz):
            text = f"{kopf}\n{notiz}"
    return schreiben(projekt, von, text, name=name, bilder=bilder, bezug=bezug, art=art, status=status, arten=arten,
                     braucht_antwort=braucht, schluessel=schl, zeit=zeit)


def bei_status(projekt: str, a: dict, eintrag: dict) -> None:
    """Aufruf aus auftraege.status_setzen (nach dem Speichern)."""
    _still(lambda: status_nachricht(projekt, a, eintrag, len(a.get("verlauf") or []) - 1))


def bei_hinweis(projekt: str, a: dict) -> None:
    """Aufruf aus auftraege.hinweis_anhaengen (Verlaufseintrag mit ``hinweis: true``, ohne Statuswechsel)."""
    _still(lambda: status_nachricht(projekt, a, (a.get("verlauf") or [{}])[-1], len(a.get("verlauf") or []) - 1))


def angelegt_nachricht(projekt: str, a: dict, *, uebernahme: bool = False) -> dict | None:
    absender = str(a.get("absender") or "").strip()
    von = "timo" if absender.lower() in ("", "timo") else ("system" if absender.lower() in ("programm", "fremd") else "ki")
    text = f"📥 Neuer Auftrag: {a.get('titel') or a.get('id')}"
    if a.get("beschreibung"):
        text += "\n" + str(a["beschreibung"]).strip()
    return schreiben(projekt, von, text, name=("Timo" if von == "timo" else absender), bezug=_auftrag_bezug(a),
                     art="status", status="eingang", braucht_antwort=False, schluessel=f"angelegt:{a.get('id')}",
                     zeit=a.get("erstellt") if uebernahme else None)


def bei_anlegen(projekt: str, a: dict) -> None:
    _still(lambda: angelegt_nachricht(projekt, a))


def bei_bearbeitung(projekt: str, a: dict, fertig: bool = False) -> None:
    """auftraege.bearbeitung_setzen/-beenden: „KI arbeitet daran“ bzw. „fertig“."""
    def tun():
        b = a.get("bearbeitung") or {}
        wer = b.get("wer") or QUELLE.get("name") or "KI"
        if fertig:
            text = f"✓ Bearbeitung beendet – {a.get('titel') or a.get('id')}"
            schl = None
        else:
            text = f"🛠 KI arbeitet daran: {wer} – {a.get('titel') or a.get('id')}"
            schl = f"bearbeitung:{a.get('id')}:{b.get('seit')}"
        return schreiben(projekt, "system", text, bezug=_auftrag_bezug(a), art="status",
                         status="bearbeitung_ende" if fertig else "bearbeitung", schluessel=schl)
    _still(tun)


# ---------------------------------------------------------------------------------------------- Übernahme alter Verläufe
UEBERNAHME_DATEI = "chat_uebernahme.json"


def uebernahme(projekt: str) -> int:
    """Den bisherigen Verlauf aller Aufträge eines Projekts in den Chat übernehmen (einmal; wiederholbar ohne Duplikate).

    Liest nur aus auftraege/ – an den Aufträgen ändert sich nichts. Übernommene Nachrichten tragen ihre alte Zeit und
    gelten als gelesen. Rückgabe: Zahl der neuen Nachrichten."""
    from core.dienste import auftraege
    vor = letzte_nr(projekt)
    for a in auftraege.liste(projekt):
        angelegt_nachricht(projekt, a, uebernahme=True)
        for i, e in enumerate(a.get("verlauf") or []):
            if isinstance(e, dict):
                status_nachricht(projekt, a, e, i, quelle={"von": "system"}, uebernahme=True)
    neu = [m["id"] for m in alle(projekt) if int(m.get("nr") or 0) > vor and str(m.get("schluessel", "")).startswith(("angelegt:", "verlauf:"))]
    if neu:
        gelesen_setzen(projekt, neu)                   # Geschichte: gilt als gelesen (in einem Rutsch)
    d.json_schreiben(chat_dir(projekt) / UEBERNAHME_DATEI, {"zeit": d.jetzt(), "neu": len(neu), "version": 1})
    return len(neu)


def uebernahme_noetig(projekt: str) -> bool:
    try:
        return not (chat_dir(projekt) / UEBERNAHME_DATEI).is_file()
    except FileNotFoundError:
        return False


def uebernahme_alle(nur_neue: bool = True) -> dict:
    """Übernahme für alle Projekte (beim ersten Start der App). ``nur_neue``: Projekte mit Merker auslassen."""
    from core.dienste import projekte
    out = {}
    for p in projekte.liste():
        pid = p["id"]
        if nur_neue and not uebernahme_noetig(pid):
            continue
        out[pid] = _still(lambda pid=pid: uebernahme(pid)) or 0
    return out


# ---------------------------------------------------------------------------------------------- Hilfen für die Anzeige
def zeit_kurz(iso: str, jetzt: datetime | None = None) -> str:
    """„14:03“ heute, „gestern 14:03“, sonst „24.12. 14:03“."""
    try:
        t = datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return ""
    t = t if t.tzinfo else t.astimezone()
    jetzt = jetzt or datetime.now().astimezone()
    t = t.astimezone(jetzt.tzinfo)
    if t.date() == jetzt.date():
        return t.strftime("%H:%M")
    if t.date() == (jetzt - timedelta(days=1)).date():
        return "gestern " + t.strftime("%H:%M")
    return t.strftime("%d.%m. %H:%M")


def schild(m: dict) -> str:
    """Kurzes Modell-Schild „pipe_stack v2“ (leer ohne Modellbezug)."""
    b = m.get("bezug") or {}
    if not b.get("modell"):
        return ""
    return b["modell"] + (f" v{b['version']}" if b.get("version") else "")


# ---------------------------------------------------------------------------------------------- Planer (CH1)
def planer_schreiben(projekt: str | None, text: str, bezug: dict | None = None, *, bilder=None, antwort_auf=None,
                     braucht_antwort: bool | None = None, gespraech: str | None = None, an: str | None = None) -> dict:
    """Nachricht des Planers (Entwicklungs-Session). Ohne Gesprächsbezug ein Hinweis an die Modellbau-KI: weckt
    ``chat_warten`` und steht in ``chat_offen``, bis die KI ihn per ``antwort_auf`` beantwortet. CH1: Mit
    ``antwort_auf`` auf eine Nachricht von Timo an den Planer (oder ``gespraech`` eines Planer-Gesprächs) ist es die
    Antwort an Timo – sie steht in diesem Gespräch und braucht keine Antwort der KI. ``projekt`` None/"" = allgemein."""
    if gespraech and not an:
        an = next((g["an"] for g in gespraeche(projekt or None) if g["id"] == gespraech), None)
    return schreiben(projekt or None, "planer", text, name="Planer", bilder=bilder, bezug=bezug,
                     antwort_auf=antwort_auf, braucht_antwort=braucht_antwort, gespraech=gespraech, an=an)


# ---------------------------------------------------------------------------------------------- Planer benachrichtigen (CH1)
def planer_einstellung() -> dict | None:
    """Lokaler Benachrichtigungsbefehl (``daten/planer_benachrichtigung.json``, nicht im Repo):
    ``{"befehl": [Programm, Argument, …], "eingabe": "datei"|"stdin", "timeout_s": 60, "arbeitsordner": Pfad}``.
    None, wenn nichts (Gültiges) eingetragen ist."""
    try:
        e = json.loads((pfade.daten() / PLANER_EINSTELLUNG).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(e, dict):
        return None
    befehl = e.get("befehl")
    if not isinstance(befehl, list) or not befehl or not all(isinstance(x, str) and x for x in befehl):
        return None
    return e


def planer_wird_benachrichtigt() -> bool:
    return planer_einstellung() is not None


def _planer_post(projekt: str | None, m: dict) -> Path:
    """Die Nachricht als JSON-Datei für den Planer (Text nie in einer Kommandozeile)."""
    ordner = pfade.daten() / PLANER_POST
    ordner.mkdir(parents=True, exist_ok=True)
    antwort = ["python", "-m", "core.dienste.chat", "planer", projekt or "-", "<Antworttext>", "--antwort-auf", m["id"]]
    daten = {"id": m["id"], "nr": m.get("nr"), "projekt": projekt or "", "zeit": m.get("zeit"), "text": m.get("text", ""),
             "gespraech": m.get("gespraech", ""), "gespraech_art": m.get("gespraech_art", ""), "bezug": m.get("bezug") or {},
             "anhaenge": m.get("anhaenge") or [],
             "bilder_pfade": [str(bild_pfad(projekt, b)) for b in m.get("bilder") or []],
             "antworten_mit": antwort,
             "hinweis": "Antwort im Ordner programm/ mit dem Befehl aus antworten_mit (Text als ein Argument)."}
    ziel = ordner / f"{m['id']}.json"
    tmp = ziel.with_suffix(".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, ziel)
    return ziel


def planer_benachrichtigen(projekt: str | None, m: dict, *, warten_s: float | None = None):
    """Neue Nachricht von Timo an den Planer: den eingestellten Befehl im Hintergrund ausführen.

    Der Befehl ist eine Argumentliste (keine Shell). Platzhalter in den Argumenten: ``{datei}`` (JSON-Datei mit der
    Nachricht), ``{id}``, ``{projekt}`` (leer = allgemein), ``{gespraech}`` – nie der Nachrichtentext selbst. Den Text
    gibt es nur über die Datei bzw. (``"eingabe": "stdin"``) als JSON auf stdin. Dazu Umgebungsvariablen
    KNETOMATI_PLANER_DATEI / _ID / _PROJEKT / _GESPRAECH. Läuft der Befehl mit Rückgabe 0, gilt die Nachricht als
    „an Planer gemeldet“. Ohne Einstellung: nichts (Rückgabe None). Sonst der Hintergrund-Thread
    (``warten_s``: so lange auf ihn warten, für Tests)."""
    e = planer_einstellung()
    if e is None or not m or not m.get("id"):
        return None
    datei = _planer_post(projekt, m)
    werte = {"{datei}": str(datei), "{id}": str(m["id"]), "{projekt}": projekt or "", "{gespraech}": m.get("gespraech", "")}

    def ersetzen(arg: str) -> str:
        for k, v in werte.items():
            arg = arg.replace(k, v)
        return arg

    args = [ersetzen(a) for a in e["befehl"]]
    stdin = e.get("eingabe") == "stdin"
    try:
        timeout = max(1.0, min(float(e.get("timeout_s") or 60), 3600.0))
    except (TypeError, ValueError):
        timeout = 60.0
    umgebung = dict(os.environ, KNETOMATI_PLANER_DATEI=str(datei), KNETOMATI_PLANER_ID=str(m["id"]),
                    KNETOMATI_PLANER_PROJEKT=projekt or "", KNETOMATI_PLANER_GESPRAECH=m.get("gespraech", ""))
    ordner = e.get("arbeitsordner") or None

    def lauf():
        import subprocess
        try:
            r = subprocess.run(args, input=datei.read_bytes() if stdin else None,
                               stdin=None if stdin else subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, timeout=timeout, env=umgebung, cwd=ordner, shell=False,
                               start_new_session=True)
        except (OSError, subprocess.SubprocessError, ValueError) as f:
            print(f"Planer-Benachrichtigung: {type(f).__name__}: {f}", file=sys.stderr, flush=True)
            return
        if r.returncode == 0:
            _still(lambda: ki_abgeholt_setzen(projekt, [m], an="planer"))
        else:
            fehler = (r.stderr or b"").decode("utf-8", "replace").strip()[-300:]
            print(f"Planer-Benachrichtigung: Rückgabe {r.returncode} {fehler}", file=sys.stderr, flush=True)

    import threading
    t = threading.Thread(target=lauf, name="planer-benachrichtigung", daemon=True)
    t.start()
    if warten_s:
        t.join(warten_s)
    return t


def main(argv=None) -> int:
    """``python -m core.dienste.chat planer <projekt|-> "<text>" [--bild PFAD …] [--modell M] [--bereich B]
    [--auftrag A] [--antwort-auf ID …] [--gespraech G] [--ohne-antwort]`` – „-“ als Projekt: allgemeiner Chat.
    Mit ``--antwort-auf`` wird der Chat der beantworteten Nachricht genommen, auch wenn ``projekt`` nicht passt.
    ``python -m core.dienste.chat planer-offen [<projekt|->]``: Nachrichten von Timo an den Planer ohne Antwort."""
    import argparse
    ap = argparse.ArgumentParser(prog="python -m core.dienste.chat", description="Werkstatt-Chat von der Kommandozeile")
    unter = ap.add_subparsers(dest="befehl", required=True)
    pl = unter.add_parser("planer", help="Nachricht des Planers an die Modellbau-KI schreiben")
    pl.add_argument("projekt", help="Projekt-ID oder „-“ für den allgemeinen Chat")
    pl.add_argument("text")
    pl.add_argument("--bild", action="append", default=[])
    pl.add_argument("--modell")
    pl.add_argument("--bereich")
    pl.add_argument("--auftrag")
    pl.add_argument("--antwort-auf", action="append", default=[],
                    help="ID der beantworteten Nachricht – die Antwort steht dann in deren Gespräch")
    pl.add_argument("--gespraech", help="Gesprächs-ID (sonst aus --antwort-auf)")
    pl.add_argument("--ohne-antwort", action="store_true", help="nur zur Info (zählt nicht als offen)")
    po = unter.add_parser("planer-offen", help="Nachrichten von Timo an den Planer ohne Antwort (JSON)")
    po.add_argument("projekt", nargs="?", default=None, help="Projekt-ID oder „-“; ohne Angabe: alle Chats")
    a = ap.parse_args(argv)
    if a.befehl == "planer-offen":
        liste = [None if a.projekt in ("-", "") else a.projekt] if a.projekt is not None else chats()
        out = [dict(mit_pfaden(p, m), projekt=p or "") for p in liste for m in offen_planer(p)]
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    projekt = None if a.projekt in ("-", "") else a.projekt
    for mid in a.antwort_auf:                         # CH1: Antwort gehört in den Chat der beantworteten Nachricht
        f = finde_nachricht(mid, projekt)
        if f is not None:
            projekt = f[0]
            break
    bezug = {k: getattr(a, k) for k in ("modell", "bereich", "auftrag") if getattr(a, k)} or None
    try:
        m = planer_schreiben(projekt, a.text, bezug, bilder=a.bild or None, antwort_auf=a.antwort_auf or None,
                             braucht_antwort=False if a.ohne_antwort else None, gespraech=a.gespraech)
    except (ValueError, FileNotFoundError) as e:
        print(f"Fehler: {e}", file=sys.stderr)
        return 1
    print(json.dumps({"id": m["id"], "nr": m["nr"], "projekt": projekt, "gespraech": m.get("gespraech"),
                      "an": kanal(m)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":                       # pragma: no cover
    sys.exit(main())
