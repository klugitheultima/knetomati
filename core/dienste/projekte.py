"""Projekte, Bereiche, Modelle, Versionen auf der Platte."""
from __future__ import annotations

import tomllib
from pathlib import Path

from core import pfade
from core.dienste import _datei as d

ENGINES = ("godot", "web", "unreal", "dateien")


def projekt_pfad(projekt_id: str) -> Path:
    p = pfade.projekte_dir() / projekt_id
    if not (p / "projekt.toml").is_file():
        raise FileNotFoundError(f"Projekt nicht gefunden: {projekt_id}")
    return p


def liste() -> list[dict]:
    out = []
    wurzel = pfade.projekte_dir()
    if not wurzel.is_dir():
        return out
    for p in sorted(wurzel.iterdir()):
        if (p / "projekt.toml").is_file():
            t = lade(p.name)
            pr = t.get("projekt", {})
            out.append({"id": p.name, "name": pr.get("name", p.name), "engine": pr.get("engine", "dateien")})
    return out


def anlegen(name: str, engine: str, spielordner=None) -> dict:
    if engine not in ENGINES:
        raise ValueError(f"Unbekannte Engine: {engine} (erlaubt: {', '.join(ENGINES)})")
    wurzel = pfade.projekte_dir()
    pid = d.eindeutig(d.slug(name), lambda k: (wurzel / k).exists())
    p = wurzel / pid
    for sub in ("eingang", "bereiche", "auftraege", "lieferungen", "wissen"):
        (p / sub).mkdir(parents=True, exist_ok=True)
    pr = {"name": name, "engine": engine}
    if spielordner:
        pr["spielordner"] = str(spielordner)
    d.schreiben(p / "projekt.toml", d.toml_text({"projekt": pr, "einheiten": {"laenge": "m", "oben": "+Y"},
                                                  "budgets": {}}))
    d.schreiben(p / "CREDITS.md", f"# Credits – {name}\n\n")
    return {"id": pid, "name": name, "engine": engine}


def lade(projekt_id: str) -> dict:
    with open(projekt_pfad(projekt_id) / "projekt.toml", "rb") as f:
        return tomllib.load(f)


def _abschnitt_text(name: str, werte: dict) -> list[str]:
    return d.toml_text({name: werte}).rstrip("\n").split("\n")


def _abschnitte_schreiben(projekt_id: str, aenderungen: dict) -> dict:
    """Ersetzt einzelne einfache Tabellen (``[projekt]``, ``[spiel]`` …) in ``projekt.toml`` und lässt den Rest der Datei
    wörtlich stehen – Kommentare, ``[[konventionen…]]``-Listen und Reihenfolge bleiben erhalten. ``werte`` None entfernt
    die Tabelle. Passt das Ergebnis nicht exakt zum erwarteten Inhalt, wird die ganze Datei neu geschrieben (Inhalt bleibt)."""
    pfad = projekt_pfad(projekt_id) / "projekt.toml"
    alt_text = pfad.read_text(encoding="utf-8")
    erwartet = tomllib.loads(alt_text)
    zeilen = alt_text.split("\n")

    def block(name):                          # (Kopfzeile, Ende ohne nachfolgende Leer-/Kommentarzeilen) oder None
        kopf = next((i for i, z in enumerate(zeilen) if z.strip() == f"[{name}]"), None)
        if kopf is None:
            return None
        ende = next((i for i in range(kopf + 1, len(zeilen)) if zeilen[i].lstrip().startswith("[")), len(zeilen))
        while ende > kopf + 1 and (not zeilen[ende - 1].strip() or zeilen[ende - 1].lstrip().startswith("#")):
            ende -= 1                         # Kommentare/Leerzeilen vor der nächsten Tabelle gehören zu jener
        return kopf, ende

    for name, werte in aenderungen.items():
        if werte is None:
            erwartet.pop(name, None)
        else:
            erwartet[name] = dict(werte)
        neu = _abschnitt_text(name, werte) if werte is not None else []
        b = block(name)
        if b is not None:
            kopf, ende = b
            if not neu:                       # ganze Tabelle weg: die Leerzeilen danach mit entfernen
                while ende < len(zeilen) and not zeilen[ende].strip():
                    ende += 1
            zeilen[kopf:ende] = neu
        elif neu:
            pb = block("projekt") if name != "projekt" else None
            if pb is not None:                # neue Tabelle direkt hinter [projekt], nicht ans Dateiende
                zeilen[pb[1]:pb[1]] = [""] + neu
            else:
                while zeilen and not zeilen[-1].strip():
                    zeilen.pop()
                zeilen += ([""] if zeilen else []) + neu
    text = "\n".join(zeilen).rstrip("\n") + "\n"
    try:
        stimmt = tomllib.loads(text) == erwartet
    except tomllib.TOMLDecodeError:
        stimmt = False
    d.schreiben(pfad, text if stimmt else d.toml_text(erwartet))
    return erwartet


def spielordner_setzen(projekt_id: str, ordner) -> dict:
    """Verbindet das Projekt mit einem Spielordner (nur lesen) oder löst die Verbindung (``ordner`` leer/None).
    Gleichbedeutend mit ``[spiel] verbindung = "ordner"``; eine Spiel-Session-Verbindung wird dabei ersetzt."""
    t = lade(projekt_id)
    pr = dict(t.get("projekt", {}))
    if ordner:
        pfad = Path(str(ordner)).expanduser()
        if not pfad.is_dir():
            raise FileNotFoundError(f"Ordner nicht gefunden: {pfad}")
        pr["spielordner"] = str(pfad)
    else:
        pr.pop("spielordner", None)
    aend = {"projekt": pr}
    sp = t.get("spiel")
    if isinstance(sp, dict) and sp.get("verbindung") not in (None, "ordner"):
        aend["spiel"] = {**sp, "verbindung": "ordner"} if ordner else None
    return _abschnitte_schreiben(projekt_id, aend)


# ---------------------------------------------------------------------------------------------- Verbindung zum Spiel
VERBINDUNGSARTEN = ("ordner", "session")
TEXT_SESSION = "🟢 verbunden über Spiel-Session – Lieferung als ZIP-Paket"
ERKLAERUNG_SESSION = ("Knet-O-MatI fasst den Spielordner nicht an; die Spiel-Session holt fertige Pakete aus "
                      "‚Lieferungen‘ ab.")


def spiel_verbindung(projekt_id: str) -> dict:
    """Wie ist das Projekt mit seinem Spiel verbunden? Eine Quelle für alle Anzeigen (App und MCP).

    ``projekt.toml``::

        [spiel]
        verbindung = "session"     # oder "ordner" (= bisheriges [projekt] spielordner)
        name = "…"                 # Anzeigename des Spiels
        adresse = "…"              # Adresse der Spiel-Session (z. B. für Nachrichten zwischen KI-Sitzungen)
        lieferung = "pakete"       # Lieferung als ZIP-Paket in lieferungen/

    Ergebnis: {art: "session"|"ordner"|"keine", verbunden, text, kurz, fertig_text, erklaerung, name, adresse,
    lieferung, lieferordner, spielordner, liest_spielordner, schreibt_ins_spiel (immer False)}."""
    t = lade(projekt_id)
    pr = t.get("projekt", {}) or {}
    sp = t.get("spiel", {}) if isinstance(t.get("spiel"), dict) else {}
    art = str(sp.get("verbindung") or "").strip().lower() or ("ordner" if pr.get("spielordner") else "keine")
    if art not in VERBINDUNGSARTEN:
        art = "keine"
    name = str(sp.get("name") or "").strip()
    out = {"art": art, "verbunden": False, "name": name, "adresse": str(sp.get("adresse") or "").strip(),
           "lieferung": str(sp.get("lieferung") or "pakete"),
           "lieferordner": str(projekt_pfad(projekt_id) / "lieferungen"),
           "spielordner": "", "liest_spielordner": False, "schreibt_ins_spiel": False}
    if art == "session":
        wer = f"Spiel-Session „{name}“" if name else "Spiel-Session"
        out.update(verbunden=True, text=TEXT_SESSION, kurz=wer, erklaerung=ERKLAERUNG_SESSION,
                   fertig_text=(f"Wird als Paket für die {wer} bereitgestellt – sie holt es aus den Lieferungen ab. "
                                "Du kannst es zusätzlich selbst speichern:"))
        return out
    ordner = str(pr.get("spielordner") or "")
    if art == "ordner" and ordner:
        da = Path(ordner).is_dir()
        out.update(verbunden=True, spielordner=ordner, liest_spielordner=da, kurz="Spielordner",
                   text=("🟢 verbunden über Spielordner (nur lesen) – Lieferung über „lieferungen“" if da
                         else "🟡 Spielordner verbunden, aber gerade nicht erreichbar"),
                   erklaerung=("Knet-O-MatI liest im Spielordner nur mit (zum Übernehmen von Bestand) und schreibt nie "
                               "hinein. Fertige Modelle liegen in ‚Lieferungen‘ bereit."),
                   fertig_text="Das Paket liegt zum Abholen bereit – dein Spiel holt es dort ab. Du kannst es auch selbst speichern:")
        return out
    out.update(art="keine", kurz="", text="⚪ kein Spiel verbunden – Modelle lassen sich einzeln speichern",
               erklaerung=("Du brauchst keins: Modelle lassen sich auch einzeln speichern. Verbinde einen Spielordner, wenn du "
                           "vorhandene Modelle übernehmen willst – oder eine Spiel-Session, die fertige Pakete abholt."),
               fertig_text="Dieses Projekt ist mit keinem Spiel verbunden. Speichere das Modell dorthin, wo du es brauchst:")
    return out


def spiel_verbindung_setzen(projekt_id: str, art: str | None, name: str = "", adresse: str = "",
                            ordner=None) -> dict:
    """Verbindung zum Spiel setzen: ``art`` "session" (Name, Adresse; Lieferung als Paket), "ordner" (wie
    ``spielordner_setzen``) oder None/"keine" (Verbindung lösen). Gibt ``spiel_verbindung`` zurück."""
    art = (art or "keine").strip().lower()
    if art == "ordner":
        spielordner_setzen(projekt_id, ordner)
    elif art == "session":
        sp = dict(lade(projekt_id).get("spiel", {}) or {})
        sp.update(verbindung="session", name=str(name or "").strip(), adresse=str(adresse or "").strip(),
                  lieferung=sp.get("lieferung") or "pakete")
        _abschnitte_schreiben(projekt_id, {"spiel": sp})
    elif art == "keine":
        t = lade(projekt_id)
        pr = dict(t.get("projekt", {}))
        pr.pop("spielordner", None)
        _abschnitte_schreiben(projekt_id, {"projekt": pr, "spiel": None})
    else:
        raise ValueError(f"Unbekannte Verbindungsart: {art} (erlaubt: ordner, session, keine)")
    return spiel_verbindung(projekt_id)


def budget(projekt_id: str, bereich_id: str):
    return lade(projekt_id).get("budgets", {}).get(bereich_id)


def _bereich_dir(projekt_id: str, bereich_id: str) -> Path:
    return projekt_pfad(projekt_id) / "bereiche" / bereich_id


def versionen_liste(modell_dir: Path) -> list[int]:
    vd = modell_dir / "versionen"
    ns = []
    if vd.is_dir():
        for p in vd.iterdir():
            if p.is_dir() and p.name.startswith("v") and p.name[1:].isdigit():
                ns.append(int(p.name[1:]))
    return sorted(ns)


def baum(projekt_id: str) -> dict:
    wurzel = projekt_pfad(projekt_id) / "bereiche"
    bereiche = []
    if wurzel.is_dir():
        for b in sorted(wurzel.iterdir()):
            if not b.is_dir():
                continue
            meta = d.json_lesen(b / "bereich.json", {})
            modelle = []
            for m in sorted(b.iterdir()):
                if m.is_dir() and (m / "modell.json").is_file():
                    mj = d.json_lesen(m / "modell.json")
                    modelle.append({"id": m.name, "name": mj.get("name", m.name),
                                    "status": mj.get("status", ""), "versionen": versionen_liste(m)})
            bereiche.append({"id": b.name, "name": meta.get("name", b.name), "modelle": modelle})
    return {"bereiche": bereiche}


def stand() -> tuple:
    """Fingerabdruck aller Projektbäume auf der Platte (nur Verzeichnisnamen und Änderungszeiten, kein Dateiinhalt).

    Ändert sich, sobald jemand von außen (KI/MCP, ein anderer Worker, der Dateimanager) ein Projekt, einen Bereich,
    ein Modell oder eine Version anlegt, löscht oder umbenennt – oder den Status/die Wünsche eines Modells ändert.
    Billig genug, um ihn alle paar Sekunden abzufragen."""
    import os

    def mtime(p) -> int:
        try:
            return os.stat(p).st_mtime_ns
        except OSError:
            return 0

    def ordner(p) -> list[str]:
        try:
            return sorted(e.name for e in os.scandir(p) if e.is_dir(follow_symlinks=False))
        except OSError:
            return []

    out = []
    wurzel = pfade.projekte_dir()
    for pid in ordner(wurzel):
        pp = wurzel / pid
        if not (pp / "projekt.toml").is_file():
            continue
        out.append(("p", pid, mtime(pp / "projekt.toml")))
        for bid in ordner(pp / "bereiche"):
            bp = pp / "bereiche" / bid
            out.append(("b", pid, bid, mtime(bp / "bereich.json")))
            for mid in ordner(bp):
                mp = bp / mid
                if not (mp / "modell.json").is_file():
                    continue
                out.append(("m", pid, bid, mid, mtime(mp / "modell.json"), mtime(mp / "modell.md"),
                            tuple(v for v in ordner(mp / "versionen") if v.startswith("v"))))
    return tuple(out)


def bereich_anlegen(projekt_id: str, name: str) -> str:
    wurzel = projekt_pfad(projekt_id) / "bereiche"
    bid = d.slug(name)
    if (wurzel / bid / "bereich.json").is_file():
        return bid
    d.json_schreiben(wurzel / bid / "bereich.json", {"id": bid, "name": name})
    return bid


def bereich_lade(projekt_id: str, bereich_id: str) -> dict:
    p = _bereich_dir(projekt_id, bereich_id) / "bereich.json"
    if not p.is_file():
        raise FileNotFoundError(f"Bereich nicht gefunden: {bereich_id}")
    return d.json_lesen(p)


def bereich_speichern(projekt_id: str, bereich_id: str, aenderungen: dict) -> dict:
    """Felder in bereich.json ergänzen/ändern (z. B. „baugruppen“: Exportregeln für alle Modelle des Bereichs)."""
    p = _bereich_dir(projekt_id, bereich_id) / "bereich.json"
    bj = bereich_lade(projekt_id, bereich_id)
    bj.update(aenderungen)
    d.json_schreiben(p, bj)
    return bj


def modell_anlegen(projekt_id: str, bereich_id: str, name: str) -> str:
    bd = _bereich_dir(projekt_id, bereich_id)
    if not bd.is_dir():
        raise FileNotFoundError(f"Bereich nicht gefunden: {bereich_id}")
    mid = d.eindeutig(d.slug(name), lambda k: (bd / k).exists())
    md = bd / mid
    (md / "quellen").mkdir(parents=True)
    (md / "versionen").mkdir()
    erstellt = d.jetzt()
    d.json_schreiben(md / "modell.json", {"id": mid, "name": name, "bereich": bereich_id,
                                           "status": "neu", "masse": [], "erstellt": erstellt})
    d.schreiben(md / "modell.md", f"name: {name}\nbereich: {bereich_id}\nerstellt: {erstellt}\n\n")
    d.json_schreiben(md / "quellen" / "quellen.json", [])
    return mid


def modell_pfad(projekt_id: str, bereich_id: str, modell_id: str) -> Path:
    p = _bereich_dir(projekt_id, bereich_id) / modell_id
    if not (p / "modell.json").is_file():
        raise FileNotFoundError(f"Modell nicht gefunden: {bereich_id}/{modell_id}")
    return p


def modell_lade(projekt_id: str, bereich_id: str, modell_id: str) -> dict:
    return d.json_lesen(modell_pfad(projekt_id, bereich_id, modell_id) / "modell.json")


def modell_speichern(projekt_id: str, bereich_id: str, modell_id: str, aenderungen: dict) -> dict:
    p = modell_pfad(projekt_id, bereich_id, modell_id) / "modell.json"
    mj = d.json_lesen(p)
    mj.update(aenderungen)
    d.json_schreiben(p, mj)
    return mj


def neue_version(projekt_id: str, bereich_id: str, modell_id: str) -> tuple[int, Path]:
    md = modell_pfad(projekt_id, bereich_id, modell_id)
    vs = versionen_liste(md)
    n = (max(vs) + 1) if vs else 1
    vp = md / "versionen" / f"v{n}"
    (vp / "vorschau").mkdir(parents=True)
    return n, vp


def version_pfad(projekt_id: str, bereich_id: str, modell_id: str, n: int) -> Path:
    vp = modell_pfad(projekt_id, bereich_id, modell_id) / "versionen" / f"v{int(n)}"
    if not vp.is_dir():
        raise FileNotFoundError(f"Version nicht gefunden: {modell_id} v{n}")
    return vp
