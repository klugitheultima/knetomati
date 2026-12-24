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


def spielordner_setzen(projekt_id: str, ordner) -> dict:
    """Verbindet das Projekt mit einem Spielordner (nur lesen) oder löst die Verbindung (``ordner`` leer/None)."""
    t = lade(projekt_id)
    pr = dict(t.get("projekt", {}))
    if ordner:
        pfad = Path(str(ordner)).expanduser()
        if not pfad.is_dir():
            raise FileNotFoundError(f"Ordner nicht gefunden: {pfad}")
        pr["spielordner"] = str(pfad)
    else:
        pr.pop("spielordner", None)
    t["projekt"] = pr
    d.schreiben(projekt_pfad(projekt_id) / "projekt.toml", d.toml_text(t))
    return t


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
