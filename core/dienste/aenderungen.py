"""Änderungsbericht je Version (AE1): „Was ist neu in vN?“ – in Timos Sprache, Wunsch für Wunsch.

Datei ``versionen/vN/aenderungen.json`` (Beilage neben dem Manifest, geschrieben über ``versionsschutz.nachtrag``)::

    {"version": N, "quell_version": Q, "zeit", "von", "kurz": "1–2 Sätze, was neu ist",
     "wuensche": [{"wunsch_id", "markierung": nr|None, "version": Q, "text": Timos Wunsch (kurz),
                   "status": umgesetzt|teilweise|nicht_umgesetzt|rueckfrage|None, "umsetzung": "wie, ohne Fachjargon",
                   "bild": "aenderungen/<datei>" (optional, Vorher/Nachher)}],
     "sonstiges": [Änderungen, die Timo nicht gewünscht hat], "offen": [was offen bleibt]}

Die Wünsche beziehen sich auf die Vorversion (``quell_version``, Standard: die nächstältere Version). Sie werden
automatisch vorbelegt (``wuensche_vorbelegen``): Markierungen der Vorversion (``wunsch_id`` „m<nr>“), Wünsche aus dem
Chat ohne Markierung (``wunsch_id`` = Chat-ID) und – nur wenn es sonst nichts gibt – die freie Anmerkung im Manifest
(„anmerkung“). Prüfpunkt „Änderungsbericht“: „fehlt“, solange die neueste Version zu Wünschen der Vorversion keinen
Bericht hat oder ein Wunsch noch ohne Status ist. Alte Versionen ohne Bericht bekommen keinen (keine Migration).
"""
from __future__ import annotations

import re
from pathlib import Path

from core.dienste import _datei as d
from core.dienste import versionsschutz

DATEI = "aenderungen.json"
BILDER = "aenderungen"
STATUS = ("umgesetzt", "teilweise", "nicht_umgesetzt", "rueckfrage")
STATUS_TEXT = {"umgesetzt": "umgesetzt", "teilweise": "teilweise", "nicht_umgesetzt": "nicht umgesetzt",
               "rueckfrage": "Rückfrage"}
STATUS_ZEICHEN = {"umgesetzt": "✓", "teilweise": "◐", "nicht_umgesetzt": "✗", "rueckfrage": "?"}
_STATUS_ALIAS = {"umgesetzt": "umgesetzt", "erledigt": "umgesetzt", "ja": "umgesetzt", "fertig": "umgesetzt",
                 "teilweise": "teilweise", "teils": "teilweise", "halb": "teilweise",
                 "nicht umgesetzt": "nicht_umgesetzt", "nicht_umgesetzt": "nicht_umgesetzt", "nein": "nicht_umgesetzt",
                 "nicht": "nicht_umgesetzt", "abgelehnt": "nicht_umgesetzt",
                 "rückfrage": "rueckfrage", "rueckfrage": "rueckfrage", "frage": "rueckfrage"}
TEXT_KURZ = 300
BILD_KANTE = 1200


# ------------------------------------------------------------------------------------------------- Grundlagen
def status_normal(s) -> str | None:
    """„Nicht umgesetzt“, „Rückfrage“, „erledigt“ … → Schlüssel aus ``STATUS`` (None = kein bzw. unbekannter Status)."""
    if s is None:
        return None
    t = re.sub(r"\s+", " ", str(s).strip().lower().replace("-", " ").replace("_", " "))
    return _STATUS_ALIAS.get(t) or _STATUS_ALIAS.get(t.replace(" ", "_"))


def _kurz(text: str, n: int = TEXT_KURZ) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def _liste(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v.strip()] if v.strip() else []
    return [str(x).strip() for x in v if str(x or "").strip()]


def _teile(vd: Path) -> tuple[str, str, str]:
    """(projekt, bereich, modell) aus …/projekte/<p>/bereiche/<b>/<m>/versionen/vN."""
    vd = Path(vd)
    return vd.parents[4].name, vd.parents[2].name, vd.parents[1].name


def _versionen(vd: Path) -> list[int]:
    from core.dienste import projekte
    return projekte.versionen_liste(Path(vd).parent.parent)


def _nummer(vd: Path) -> int | None:
    n = Path(vd).name
    return int(n[1:]) if n.startswith("v") and n[1:].isdigit() else None


def quell_version(vd) -> int | None:
    """Die Vorversion, auf die sich die Wünsche beziehen: die nächstältere vorhandene Version (sonst None)."""
    n = _nummer(vd)
    if n is None:
        return None
    aeltere = [v for v in _versionen(vd) if v < n]
    return aeltere[-1] if aeltere else None


def lesen(vd) -> dict | None:
    """Der Änderungsbericht der Version (None = keiner abgelegt)."""
    p = Path(vd) / DATEI
    if not p.is_file():
        return None
    try:
        b = d.json_lesen(p, {})
    except ValueError:
        return None
    return b if isinstance(b, dict) and b else None


# ------------------------------------------------------------------------------------------------- Vorbelegen
def _chat_wuensche(vd: Path, q: int, marken_nr: set) -> list[dict]:
    try:
        projekt, bereich, modell = _teile(vd)
        from core.dienste import chat
        msgs = chat.alle(projekt)
    except Exception:  # noqa: BLE001 – ohne Chat (Test, fremde Ablage): nur Markierungen
        return []
    out = []
    for m in msgs:
        b = m.get("bezug") or {}
        if m.get("von") != "timo" or m.get("art") != "wunsch" or b.get("modell") != modell:
            continue
        if b.get("bereich") and b.get("bereich") != bereich:
            continue
        try:
            if int(b.get("version")) != q:
                continue
        except (TypeError, ValueError):
            continue
        if b.get("markierung") is not None and b.get("markierung") in marken_nr:
            continue                          # steht schon als Markierung da
        if not str(m.get("text") or "").strip():
            continue
        out.append({"wunsch_id": str(m.get("id")), "markierung": None, "version": q, "text": _kurz(m.get("text")),
                    "quelle": "chat"})
    return out


def wuensche_vorbelegen(vd, quell: int | None = None) -> list[dict]:
    """Timos Wünsche zur Vorversion: Markierungen, Chat-Wünsche ohne Markierung, sonst die freie Anmerkung.
    Eintrag: {wunsch_id, markierung, version, text, quelle: markierung|chat|anmerkung, allgemein?}."""
    vd = Path(vd)
    q = quell if quell is not None else quell_version(vd)
    if q is None:
        return []
    qd = vd.parent / f"v{int(q)}"
    if not qd.is_dir():
        return []
    marken = d.json_lesen(qd / "markierungen.json", []) or []
    out = []
    for m in marken:
        if not isinstance(m, dict) or m.get("nr") is None:
            continue
        e = {"wunsch_id": f"m{m['nr']}", "markierung": m["nr"], "version": q, "text": _kurz(m.get("text")),
             "quelle": "markierung"}
        if m.get("allgemein") or not m.get("punkt"):
            e["allgemein"] = True
        out.append(e)
    out += _chat_wuensche(vd, q, {m.get("nr") for m in marken if isinstance(m, dict)})
    if not out:
        man = d.json_lesen(qd / "manifest.json", {}) or {}
        anm = str(man.get("anmerkung") or "").strip() if isinstance(man, dict) else ""
        if anm and (man.get("status") != "abgenommen" or man.get("vorab")):      # VL1: Vorab-Wünsche zählen
            out.append({"wunsch_id": "anmerkung", "markierung": None, "version": q, "text": _kurz(anm),
                        "quelle": "anmerkung", "allgemein": True})
    return out


# ------------------------------------------------------------------------------------------------- Jargon-Hinweis
_JARGON = re.compile(r"\b(?:[a-z]+_[a-z0-9_]+|[a-z]+\.[a-z_]+\.[a-z_.]+|\w+\.(?:glb|json|py|png|md))\b|bytegleich|"
                     r"\bextras\b|\bmanifest\b|\bmesh\b|\bnode\b", re.IGNORECASE)


def jargon(text: str) -> list[str]:
    """Wörter, die nach Technik klingen (Dateinamen, snake_case, Punkt-Pfade, „bytegleich“ …) – nur als Hinweis."""
    return sorted({m.group(0) for m in _JARGON.finditer(str(text or ""))})


# ------------------------------------------------------------------------------------------------- Ablegen
def _bild_ablegen(vd: Path, quelle, name: str) -> str | None:
    q = Path(str(quelle)).expanduser()
    if not q.is_file():
        raise FileNotFoundError(f"Bild nicht gefunden: {quelle}")
    ziel_dir = vd / BILDER
    ziel_dir.mkdir(parents=True, exist_ok=True)
    ziel = ziel_dir / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name)[:40]}.png"
    try:
        from PIL import Image
        with Image.open(q) as im:
            im.load()
            if max(im.size) > BILD_KANTE:
                im.thumbnail((BILD_KANTE, BILD_KANTE))
            (im if im.mode in ("RGB", "RGBA", "L", "LA", "P") else im.convert("RGBA")).save(ziel)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"Bild nicht lesbar: {quelle} ({e})") from e
    return f"{BILDER}/{ziel.name}"


def _passt(eingabe: dict, w: dict) -> bool:
    wid = str(eingabe.get("wunsch_id") or "").strip()
    if wid and wid == w["wunsch_id"]:
        return True
    nr = eingabe.get("markierung", eingabe.get("nr"))
    if nr is None and re.fullmatch(r"m?\d+", wid):
        nr = wid.lstrip("m")
    try:
        return nr is not None and w.get("markierung") is not None and int(nr) == int(w["markierung"])
    except (TypeError, ValueError):
        return False


def fehlende(bericht: dict | None, vorlage: list[dict]) -> list[dict]:
    """Wünsche ohne Status (aus der Vorlage nicht im Bericht oder im Bericht ohne gültigen Status)."""
    ws = (bericht or {}).get("wuensche") or []
    out = [w for w in ws if status_normal(w.get("status")) is None]
    out += [v for v in vorlage if not any(_passt(w, v) for w in ws)]
    return out


def ablegen(vd, kurz: str, wuensche=None, sonstiges=None, offen=None, *, quell: int | None = None,
            wer: str = "") -> dict:
    """Änderungsbericht schreiben (ersetzt einen vorhandenen). ``wuensche``: [{wunsch_id oder markierung, status,
    umsetzung, text?, bild? (Pfad)}]. Vorbelegte Wünsche ohne Angabe bleiben mit ``status: None`` drin (Prüfpunkt
    „fehlt“). Rückgabe: {bericht, fehlt: [wunsch_id], hinweise: [...]}. Abgenommene Versionen: ``VersionGeschuetzt``."""
    vd = Path(vd)
    if not vd.is_dir():
        raise FileNotFoundError(f"Version nicht gefunden: {vd.name}")
    if not str(kurz or "").strip():
        raise ValueError("„kurz“ fehlt: 1–2 Sätze, was in dieser Version neu ist.")
    q = quell if quell is not None else quell_version(vd)
    vorlage = wuensche_vorbelegen(vd, q)
    hinweise: list[str] = []
    eingaben = [dict(w) for w in (wuensche or []) if isinstance(w, dict)]
    benutzt: set[int] = set()
    liste: list[dict] = []

    def eintrag(basis: dict, e: dict | None) -> dict:
        e = e or {}
        st_roh = e.get("status")
        st = status_normal(st_roh)
        if st_roh not in (None, "") and st is None:
            hinweise.append(f"Wunsch {basis['wunsch_id']}: Status „{st_roh}“ unbekannt – erlaubt: "
                            + ", ".join(STATUS_TEXT.values()))
        w = {"wunsch_id": basis["wunsch_id"], "markierung": basis.get("markierung"), "version": basis.get("version", q),
             "text": _kurz(e.get("text") or basis.get("text") or ""), "status": st,
             "umsetzung": str(e.get("umsetzung") or "").strip()}
        if basis.get("allgemein"):
            w["allgemein"] = True
        if e.get("bild"):
            w["bild"] = _bild_ablegen(vd, e["bild"], f"w_{basis['wunsch_id']}")
        j = jargon(w["umsetzung"])
        if j:
            hinweise.append(f"Wunsch {basis['wunsch_id']}: bitte ohne Fachbegriffe erklären ({', '.join(j[:5])})")
        return w

    for v in vorlage:
        i = next((i for i, e in enumerate(eingaben) if i not in benutzt and _passt(e, v)), None)
        if i is not None:
            benutzt.add(i)
        liste.append(eintrag(v, eingaben[i] if i is not None else None))
    for i, e in enumerate(eingaben):                       # Wünsche, die die Vorbelegung nicht kennt (z. B. ältere)
        if i in benutzt:
            continue
        wid = str(e.get("wunsch_id") or (f"m{e['markierung']}" if e.get("markierung") is not None else f"w{i + 1}"))
        liste.append(eintrag({"wunsch_id": wid, "markierung": e.get("markierung"),
                              "version": e.get("version", q), "text": e.get("text") or ""}, e))
    j = jargon(kurz)
    if j:
        hinweise.append(f"„kurz“ bitte ohne Fachbegriffe ({', '.join(j[:5])})")
    bericht = {"version": _nummer(vd), "quell_version": q, "zeit": d.jetzt(), **({"von": wer} if wer else {}),
               "kurz": str(kurz).strip(), "wuensche": liste, "sonstiges": _liste(sonstiges), "offen": _liste(offen)}
    with versionsschutz.nachtrag(vd / DATEI, wer=wer or "aenderungen"):
        d.json_schreiben(vd / DATEI, bericht)
    fehlt = [w["wunsch_id"] for w in liste if w["status"] is None]
    if fehlt:
        hinweise.append("Noch ohne Status: " + ", ".join(fehlt) + " – jeder Wunsch braucht einen Status.")
    return {"bericht": bericht, "fehlt": fehlt, "hinweise": hinweise}


# ------------------------------------------------------------------------------------------------- Prüfpunkt
def zusammenfassung(bericht: dict) -> str:
    """„3 Wünsche zu v9: 2 umgesetzt, 1 teilweise“."""
    ws = bericht.get("wuensche") or []
    zahl: dict[str, int] = {}
    for w in ws:
        zahl[w.get("status") or "ohne Status"] = zahl.get(w.get("status") or "ohne Status", 0) + 1
    teile = [f"{n} {STATUS_TEXT.get(s, s)}" for s, n in zahl.items()]
    q = bericht.get("quell_version")
    kopf = (f"{len(ws)} Wunsch" if len(ws) == 1 else f"{len(ws)} Wünsche") + (f" zu v{q}" if q else "")
    return kopf + (": " + ", ".join(teile) if teile else "")


def pruefpunkt(vd) -> dict | None:
    """Prüflisten-Eintrag „Änderungsbericht“ – nur, wenn die Vorversion Wünsche hat oder ein Bericht da ist."""
    vd = Path(vd)
    bericht = lesen(vd)
    q = (bericht or {}).get("quell_version") if bericht else quell_version(vd)
    vorlage = wuensche_vorbelegen(vd, q) if q is not None else []
    if not bericht and not vorlage:
        return None
    if bericht:
        f = fehlende(bericht, vorlage)
        if f:
            return {"punkt": "Änderungsbericht", "ok": False,
                    "text": "fehlt: Status zu " + ", ".join(w.get("wunsch_id", "?") for w in f)
                            + " (aenderungen_ablegen)"}
        return {"punkt": "Änderungsbericht", "ok": True, "text": zusammenfassung(bericht)}
    n, vs = _nummer(vd), _versionen(vd)
    man = d.json_lesen(vd / "manifest.json", {}) or {}
    if (vs and n != vs[-1]) or man.get("status") == "abgenommen":
        return {"punkt": "Änderungsbericht", "ok": None, "text": "kein Änderungsbericht (ältere Version)"}
    anz = len(vorlage)
    return {"punkt": "Änderungsbericht", "ok": False,
            "text": f"fehlt – {anz} {'Wunsch' if anz == 1 else 'Wünsche'} zu v{q} ohne Antwort (aenderungen_ablegen)"}
