"""Bauplan-Archiv (WB1): die Erzeuger-Skripte einer Version liegen bei der Version.

Beim Bauen per Skript (Weg „skript“/„prozedural“) entstehen Python-Skripte, die über Blender bzw. numpy die Teile
erzeugen. Bisher stand im Manifest nur ein Freitext (``parameter.erzeuger``, ``parameter.werkzeug``, ``skripte``), die
Skripte selbst lagen woanders und konnten sich später ändern. Jetzt bekommt jede solche Version einen Ordner::

    versionen/vN/erzeuger/
        erzeuger.json        Index: Dateien (Herkunft, sha256, Größe, Rolle), Bausteine-Module (Pfad im Programm,
                             sha256) samt Programmstand (Git-Commit, VERSION), Aufrufzeile, Parameter, Notiz, Rezept
        <skript>.py …        Kopien der Skripte (Bausteine-Module des Programms werden nicht kopiert, nur belegt)

Der Ordner ist schreibgeschützt wie die übrigen Datendateien (``versionsschutz.DATEN_ORDNER``) und wird nur einmal
geschrieben (später nur ergänzt, nie überschrieben). Abgenommene Versionen bekommen einen fehlenden Bauplan noch
nachgetragen – er ändert am gelieferten Modell nichts (Lieferungen und Pakete enthalten ``erzeuger/`` nicht).

Wege:
- ``erzeuger_ablegen(vd, dateien, aufruf, notiz)`` – ausdrücklich (Skript, MCP ``bauplan_ablegen``).
- automatisch in ``versionen.manifest_schreiben`` (``bei_ablage``): Skripte, die im Manifest-Text genannt sind, und das
  laufende Hauptskript (z. B. ``ablegen.py`` eines Modellbau-Workers, nicht die App selbst). Abschalten mit
  ``KNETOMATI_BAUPLAN=aus``.
- ``nachtragen(vd)`` – für bestehende Versionen aus dem Manifest-Text (MCP ``bauplan_nachtragen``, Standard: nur prüfen).
- Prüfliste: Punkt „Bauplan“ (Hinweis „Bauplan fehlt“ bei Skript-Versionen ohne ``erzeuger/``).
"""
from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path

from core.dienste import _datei as d
from core.dienste import versionsschutz

ORDNER = "erzeuger"
INDEX = "erzeuger.json"
FORMAT = 1
MAX_GROESSE = 2 * 1024 * 1024            # größere Dateien werden nicht kopiert (nur belegt)
SKRIPT_QUELLEN = ("skript", "prozedural", "prozedural_nach_ki_vorlage")
_TEXT_FELDER = (("parameter", "erzeuger"), ("parameter", "werkzeug"), ("parameter", "skript"), ("skripte",),
                ("eingaben",), ("parameter", "kupplung", "modul"))
_PY = re.compile(r"[\w.~/-]*[\w-]+\.py\b")

PROG = Path(__file__).resolve().parents[2]          # programm/
WERKZEUGE = PROG / "werkzeuge" / "blender"


# ------------------------------------------------------------------------------------------------- Grundlagen
def wurzel() -> Path:
    """Ordner, auf den sich Pfade wie „planung/technik/…“ beziehen (über ``programm/``)."""
    w = os.environ.get("KNETOMATI_WURZEL")
    return Path(w) if w else PROG.parent


def ordner(version_dir) -> Path:
    return Path(version_dir) / ORDNER


def vorhanden(version_dir) -> bool:
    return (ordner(version_dir) / INDEX).is_file()


def programm_stand() -> dict:
    """Git-Commit und VERSION des Programms – nur gelesen (keine git-Befehle)."""
    out: dict = {}
    try:
        out["version"] = (PROG / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    git = PROG / ".git"
    try:
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if head.startswith("ref:"):
            ref = head.split(":", 1)[1].strip()
            out["zweig"] = ref.rsplit("/", 1)[-1]
            p = git / ref
            if p.is_file():
                out["commit"] = p.read_text(encoding="utf-8").strip()
            elif (git / "packed-refs").is_file():
                for z in (git / "packed-refs").read_text(encoding="utf-8").splitlines():
                    if z.endswith(" " + ref):
                        out["commit"] = z.split()[0]
        elif re.fullmatch(r"[0-9a-f]{40}", head):
            out["commit"] = head
    except OSError:
        pass
    return out


def _im(p: Path, basis: Path) -> bool:
    try:
        p.resolve().relative_to(basis.resolve())
        return True
    except (ValueError, OSError):
        return False


def _rel(p: Path) -> str:
    """Pfad für erzeuger.json: relativ zur Wurzel bzw. zum Programm, sonst unverändert."""
    p = Path(p)
    for basis, praefix in ((PROG, "programm/"), (wurzel(), "")):
        try:
            return praefix + p.resolve().relative_to(basis.resolve()).as_posix()
        except (ValueError, OSError):
            continue
    return str(p)


def ist_programm_modul(p: Path) -> bool:
    """Datei des Programms (Bausteine, Werkzeuge, core) – wird belegt, nicht kopiert."""
    return _im(Path(p), PROG)


def _modul_eintrag(p: Path) -> dict:
    p = Path(p)
    e = {"modul": p.stem, "datei": _rel(p)}
    if p.is_file():
        e["sha256"] = d.sha256_datei(p)
    else:
        e["fehlt"] = True
    return e


# ------------------------------------------------------------------------------------------------- Text auswerten
def _aufloesen(token: str, basis: Path | None) -> Path | None:
    t = token.strip()
    if t.startswith("~"):
        t = str(Path(t).expanduser())
    if "/" not in t:
        kand = [basis / t] if basis else []
        kand.append(WERKZEUGE / t)
    elif t.startswith("/"):
        kand = [Path(t)]
    else:
        kand = [wurzel() / t, wurzel() / "planung" / "technik" / t]
        if basis is not None:
            kand.append(basis / t)
        if t.startswith("werkstatt/"):
            from core import pfade
            kand.append(pfade.werkstatt() / t.split("/", 1)[1])
        if t.startswith("programm/"):
            kand.append(PROG / t.split("/", 1)[1])
        kand.append(PROG / t)
    for k in kand:
        if k.is_file():
            return k
    return None


def pfade_aus_text(text: str) -> dict:
    """Skriptpfade aus einem Freitext wie „planung/technik/x_skripte/a.py + b.py (x_lib.py + bausteine_gebaeude.py)“.
    Ein Name ohne Ordner gilt im Ordner des zuletzt genannten Pfads, sonst bei den Blender-Werkzeugen.
    Rückgabe {"gefunden": [Path], "fehlt": [Text]} (Reihenfolge wie im Text, ohne Doppelte)."""
    gefunden: list[Path] = []
    fehlt: list[str] = []
    basis = None
    for tok in _PY.findall(str(text or "")):
        if "/" in tok:
            ziel = _aufloesen(tok, basis)
            if ziel is not None:
                basis = ziel.parent
            else:
                rest = tok.rsplit("/", 1)[0]
                kand = wurzel() / rest
                basis = kand if kand.is_dir() else basis
        else:
            ziel = _aufloesen(tok, basis)
        if ziel is None:
            if tok not in fehlt:
                fehlt.append(tok)
        elif ziel.resolve() not in [g.resolve() for g in gefunden]:
            gefunden.append(ziel)
    return {"gefunden": gefunden, "fehlt": fehlt}


def _feld(man: dict, pfad: tuple):
    o = man
    for k in pfad:
        if not isinstance(o, dict):
            return None
        o = o.get(k)
    return o


def manifest_texte(man: dict) -> list[str]:
    """Alle Freitexte im Manifest, die Erzeuger-Skripte nennen (``parameter.erzeuger`` usw.)."""
    out = []
    for f in _TEXT_FELDER:
        v = _feld(man or {}, f)
        for t in (v if isinstance(v, list) else [v]):
            if isinstance(t, str) and _PY.search(t):
                out.append(t)
    return out


def aus_manifest(man: dict) -> dict:
    """Skripte, die ein Manifest nennt: {"texte", "gefunden": [Path], "fehlt": [Text]}."""
    texte = manifest_texte(man)
    gef: list[Path] = []
    fehlt: list[str] = []
    for t in texte:
        r = pfade_aus_text(t)
        for p in r["gefunden"]:
            if p.resolve() not in [g.resolve() for g in gef]:
                gef.append(p)
        fehlt += [x for x in r["fehlt"] if x not in fehlt]
    return {"texte": texte, "gefunden": gef, "fehlt": fehlt}


_IMPORT = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_]\w*)", re.M)


def module_im_code(text: str) -> list[str]:
    """Module des Programms (Bausteine und Blender-Werkzeuge), die ein Skript importiert oder aufruft."""
    namen = set(_IMPORT.findall(text or "")) | set(re.findall(r"\b(bausteine(?:_\w+)?)\.py\b", text or ""))
    namen |= set(re.findall(r"\b(bausteine_\w+)\b", text or ""))
    return sorted(n for n in namen if (WERKZEUGE / f"{n}.py").is_file())


# ------------------------------------------------------------------------------------------------- Ablegen
def _eingabe(e) -> tuple[Path, str]:
    if isinstance(e, dict):
        return Path(str(e.get("pfad") or e.get("datei"))).expanduser(), str(e.get("rolle") or "")
    return Path(str(e)).expanduser(), ""


def _zielname(p: Path, belegt: set[str]) -> str:
    name = p.name
    if name in belegt:
        name = f"{p.parent.name}__{p.name}"
    n = 2
    basis = name
    while name in belegt:
        name = f"{Path(basis).stem}_{n}{Path(basis).suffix}"
        n += 1
    return name


def _sperren(p: Path) -> None:
    try:
        versionsschutz._sperren(p)
    except OSError:
        pass


def _zusammenfassung(idx: dict) -> dict:
    return {"ordner": ORDNER, "dateien": len(idx.get("dateien") or []),
            "bausteine": [b["modul"] for b in idx.get("bausteine") or []],
            **({"fehlt": len(idx["fehlt"])} if idx.get("fehlt") else {}),
            **({"rezept": idx["rezept"]} if idx.get("rezept") else {}),
            **({"nachgetragen": True} if idx.get("nachgetragen") else {})}


def erzeuger_ablegen(version_dir, dateien, aufruf: str = "", notiz: str = "", parameter: dict | None = None,
                     rezept: str | None = None, wer: str = "", fehlt=None, quelle_text=None,
                     nachgetragen: bool = False, hinweise=None, _manifest: dict | None = None,
                     manifest_erstellt: str | None = None) -> dict:
    """Kopien der Erzeuger-Skripte nach ``<version>/erzeuger/`` und ``erzeuger.json`` schreiben, schreibgeschützt.

    ``dateien``: Pfade (str/Path) oder {pfad, rolle} (rolle z. B. „bauen“, „ablage“, „bibliothek“). Dateien des
    Programms (``programm/…``, z. B. Bausteine) werden nicht kopiert, sondern mit sha256 und Git-Commit belegt.
    Module, die die Skripte importieren (``bausteine_gebaeude`` …), werden ebenso belegt.
    Gibt es schon einen Bauplan, werden nur neue Dateien ergänzt (nie überschrieben) – bei abgenommenen Versionen
    verweigert (``VersionGeschuetzt``). Rückgabe: Inhalt von ``erzeuger.json``."""
    vd = Path(version_dir)
    if not vd.is_dir():
        raise FileNotFoundError(f"Versionsordner fehlt: {vd}")
    od = ordner(vd)
    alt = d.json_lesen(od / INDEX, None) if vorhanden(vd) else None
    abgelegt = versionsschutz.ist_abgelegt(vd)
    if alt is not None and abgelegt and versionsschutz._status(vd) in versionsschutz.EINGEFROREN:
        raise VersionGeschuetzt(f"{vd.parent.parent.name} {vd.name} ist abgenommen und hat schon einen Bauplan – "
                                "der wird nicht mehr geändert.")
    idx = alt or {"format": FORMAT, "erstellt": d.jetzt(), "dateien": [], "bausteine": [], "programm": {}}
    belegt = {e["datei"] for e in idx["dateien"]}
    shas = {e.get("sha256") for e in idx["dateien"]}
    module: dict[str, dict] = {b["datei"]: b for b in idx.get("bausteine") or []}
    neu_fehlt = list(fehlt or [])
    od.mkdir(exist_ok=True)
    neue = []
    for e in dateien or []:
        p, rolle = _eingabe(e)
        if not p.is_absolute():
            p = (wurzel() / p) if (wurzel() / p).is_file() else p.resolve()
        if not p.is_file():
            neu_fehlt.append(str(e if not isinstance(e, dict) else e.get("pfad")))
            continue
        if ist_programm_modul(p):
            module.setdefault(_rel(p), _modul_eintrag(p))
            continue
        sha = d.sha256_datei(p)
        if sha in shas:
            continue
        groesse = p.stat().st_size
        eintrag = {"herkunft": _rel(p), "sha256": sha, "groesse": groesse}
        if rolle:
            eintrag["rolle"] = rolle
        if groesse > MAX_GROESSE:
            eintrag.update(datei=None, hinweis="zu groß, nicht kopiert")
        else:
            name = _zielname(p, belegt)
            ziel = od / name
            shutil.copyfile(p, ziel)
            _sperren(ziel)
            eintrag["datei"] = name
            belegt.add(name)
            try:
                for m in module_im_code(p.read_text(encoding="utf-8", errors="replace")):
                    mp = WERKZEUGE / f"{m}.py"
                    module.setdefault(_rel(mp), _modul_eintrag(mp))
            except OSError:
                pass
        shas.add(sha)
        idx["dateien"].append(eintrag)
        neue.append(eintrag)
    idx["bausteine"] = sorted(module.values(), key=lambda b: b["datei"])
    idx["programm"] = programm_stand()
    if aufruf:
        idx.setdefault("aufrufe", [])
        if aufruf not in idx["aufrufe"]:
            idx["aufrufe"].append(str(aufruf))
        idx["aufruf"] = idx.get("aufruf") or str(aufruf)
    if notiz:
        idx["notiz"] = (idx.get("notiz", "") + "\n" + notiz).strip() if alt else notiz
    if parameter:
        idx["parameter"] = {**(idx.get("parameter") or {}), **parameter}
    if rezept:
        idx["rezept"] = str(rezept)
    if wer:
        idx["wer"] = str(wer)
    if quelle_text:
        idx["quelle_text"] = list(quelle_text) if isinstance(quelle_text, (list, tuple)) else [str(quelle_text)]
    if nachgetragen:
        idx["nachgetragen"] = d.jetzt()
    if hinweise:
        idx["hinweise"] = list(dict.fromkeys(list(idx.get("hinweise") or []) + list(hinweise)))
    if manifest_erstellt is None and abgelegt:
        manifest_erstellt = (d.json_lesen(vd / versionsschutz.MANIFEST, {}) or {}).get("erstellt")
    if manifest_erstellt:
        idx["manifest_erstellt"] = str(manifest_erstellt)
    if neu_fehlt:
        idx["fehlt"] = list(dict.fromkeys(list(idx.get("fehlt") or []) + neu_fehlt))
    if not idx["dateien"] and not idx["bausteine"]:
        if not alt:
            shutil.rmtree(od, ignore_errors=True)
        raise ValueError("Keine der angegebenen Dateien gefunden – kein Bauplan abgelegt"
                         + (f" (fehlt: {', '.join(map(str, neu_fehlt))})" if neu_fehlt else ""))
    idx_pfad = od / INDEX
    if idx_pfad.is_file():
        versionsschutz._entsperren(idx_pfad)
    d.json_schreiben(idx_pfad, idx)
    _sperren(idx_pfad)
    zus = _zusammenfassung(idx)
    if _manifest is not None:
        _manifest["bauplan"] = zus
    elif abgelegt:
        man = d.json_lesen(vd / versionsschutz.MANIFEST, {})
        man["bauplan"] = zus
        liste = list(man.get("nachtraege") or [])
        liste.append({"datei": f"{ORDNER}/{INDEX}", "zeit": d.jetzt(), **({"von": wer} if wer else {})})
        man["nachtraege"] = liste[-50:]
        d.json_schreiben(vd / versionsschutz.MANIFEST, man)
    return idx


VersionGeschuetzt = versionsschutz.VersionGeschuetzt


def _hauptskript() -> Path | None:
    """Das laufende Hauptskript, wenn es ein eigenes Bauskript ist (nicht die App, nicht pytest, nicht Blender)."""
    m = sys.modules.get("__main__")
    f = getattr(m, "__file__", None)
    if not f or not str(f).endswith(".py"):
        return None
    p = Path(f)
    if not p.is_file() or ist_programm_modul(p) or "site-packages" in p.parts or "dist-packages" in p.parts:
        return None
    for pre in {sys.prefix, sys.base_prefix, sys.exec_prefix}:
        if pre and _im(p, Path(pre)):
            return None
    return p


def bei_ablage(version_dir, daten: dict) -> dict | None:
    """Aus ``versionen.manifest_schreiben``: Bauplan automatisch ablegen, wenn der Ablage-Weg die Skripte kennt
    (Manifest-Text nennt sie, oder ein eigenes Bauskript läuft gerade). Schreibt ``daten["bauplan"]``. Nie ein Fehler."""
    if os.environ.get("KNETOMATI_BAUPLAN", "").lower() in ("aus", "0", "nein"):
        return None
    vd = Path(version_dir)
    try:
        if vorhanden(vd) and not versionsschutz.ist_abgelegt(vd):
            alt = d.json_lesen(ordner(vd) / INDEX, {}) or {}
            if alt.get("manifest_erstellt") and alt.get("manifest_erstellt") != daten.get("erstellt"):
                shutil.rmtree(ordner(vd), ignore_errors=True)     # Rest einer ersetzten Version (Sicherung im Papierkorb)
        if vorhanden(vd) and versionsschutz.ist_abgelegt(vd):
            if "bauplan" not in daten:
                daten["bauplan"] = _zusammenfassung(d.json_lesen(ordner(vd) / INDEX, {}))
            return None
        r = aus_manifest(daten)
        dateien: list = [{"pfad": p, "rolle": "erzeuger"} for p in r["gefunden"]]
        haupt = _hauptskript()
        aufruf = ""
        if haupt is not None:
            dateien.append({"pfad": haupt, "rolle": "ablage"})
            aufruf = " ".join(["python", _rel(haupt), *sys.argv[1:]])
        if not dateien:
            if vorhanden(vd):                                  # vor dem Ablegen ausdrücklich abgelegt
                idx = d.json_lesen(ordner(vd) / INDEX, {}) or {}
                daten["bauplan"] = _zusammenfassung(idx)
            return None
        return erzeuger_ablegen(vd, dateien, aufruf=aufruf, fehlt=r["fehlt"], quelle_text=r["texte"] or None,
                                notiz="automatisch beim Ablegen", _manifest=daten,
                                manifest_erstellt=daten.get("erstellt"))
    except Exception:  # noqa: BLE001 – das Ablegen der Version darf daran nie scheitern
        return None


# ------------------------------------------------------------------------------------------------- Nachtragen, Lesen
def nachtragen(version_dir, nur_pruefen: bool = True, wer: str = "") -> dict:
    """Bauplan für eine bestehende Version aus dem Manifest-Text nachtragen.

    ``nur_pruefen`` (Standard): nichts schreiben, nur zeigen, was gefunden würde. Es wird der HEUTIGE Stand der
    Skripte kopiert – ist eine Datei nach dem Ablegen der Version geändert worden, steht das als Hinweis dabei."""
    vd = Path(version_dir)
    man = d.json_lesen(vd / versionsschutz.MANIFEST, None)
    if not isinstance(man, dict):
        raise FileNotFoundError(f"{vd.name}: kein Manifest – Version nicht abgelegt")
    r = aus_manifest(man)
    erstellt = str(man.get("erstellt") or "")
    hinweise = []
    from datetime import datetime
    try:
        t0 = datetime.fromisoformat(erstellt).timestamp() if erstellt else None
    except ValueError:
        t0 = None
    for p in r["gefunden"]:
        if t0 and not ist_programm_modul(p) and p.stat().st_mtime > t0 + 60:
            hinweise.append(f"{_rel(p)} wurde nach dem Ablegen der Version geändert – Kopie ist der heutige Stand")
    plan = {"version": vd.name, "schon_vorhanden": vorhanden(vd), "texte": r["texte"],
            "dateien": [_rel(p) for p in r["gefunden"] if not ist_programm_modul(p)],
            "bausteine": [_rel(p) for p in r["gefunden"] if ist_programm_modul(p)],
            "fehlt": r["fehlt"], "hinweise": hinweise}
    if nur_pruefen or plan["schon_vorhanden"] or not r["gefunden"]:
        plan["geschrieben"] = False
        if not r["gefunden"] and not plan["schon_vorhanden"]:
            plan["grund"] = "keine Skripte im Manifest-Text gefunden"
        return plan
    idx = erzeuger_ablegen(vd, [{"pfad": p, "rolle": "erzeuger"} for p in r["gefunden"]], fehlt=r["fehlt"],
                           quelle_text=r["texte"], nachgetragen=True, hinweise=hinweise, wer=wer,
                           notiz="nachgetragen aus dem Manifest-Text")
    plan["geschrieben"] = True
    plan["bauplan"] = _zusammenfassung(idx)
    return plan


def lesen(version_dir, mit_inhalt: bool = False, hoechstens: int = 60000) -> dict | None:
    """``erzeuger.json`` einer Version (None ohne Bauplan); ``mit_inhalt``: Text der Skripte (gekürzt)."""
    vd = Path(version_dir)
    if not vorhanden(vd):
        return None
    idx = d.json_lesen(ordner(vd) / INDEX, {})
    if mit_inhalt:
        rest = hoechstens
        for e in idx.get("dateien") or []:
            p = ordner(vd) / str(e.get("datei") or "")
            if e.get("datei") and p.is_file() and rest > 0:
                t = p.read_text(encoding="utf-8", errors="replace")
                e["inhalt"] = t[:rest] + ("\n# … gekürzt" if len(t) > rest else "")
                rest -= len(t)
    return idx


def pruefen(version_dir) -> list[str]:
    """Probleme eines vorhandenen Bauplans (fehlende/geänderte Kopien). Leer = in Ordnung."""
    vd = Path(version_dir)
    idx = d.json_lesen(ordner(vd) / INDEX, {}) or {}
    out = []
    for e in idx.get("dateien") or []:
        if not e.get("datei"):
            continue
        p = ordner(vd) / e["datei"]
        if not p.is_file():
            out.append(f"fehlt: {e['datei']}")
        elif e.get("sha256") and d.sha256_datei(p) != e["sha256"]:
            out.append(f"geändert: {e['datei']}")
    return out


def braucht_bauplan(man: dict) -> bool:
    return str((man or {}).get("quelle") or "") in SKRIPT_QUELLEN or bool(manifest_texte(man or {}))


def pruefpunkt(version_dir, man: dict | None = None) -> dict | None:
    """Prüflisten-Eintrag „Bauplan“: nur bei Skript-Versionen bzw. wenn ein Bauplan da ist."""
    vd = Path(version_dir)
    if man is None:
        man = d.json_lesen(vd / versionsschutz.MANIFEST, {}) or {}
    if vorhanden(vd):
        idx = d.json_lesen(ordner(vd) / INDEX, {}) or {}
        probleme = pruefen(vd)
        n = len(idx.get("dateien") or [])
        b = [x["modul"] for x in idx.get("bausteine") or []]
        text = f"{n} Skript(e) in erzeuger/" + (f", Bausteine: {', '.join(b)}" if b else "")
        if idx.get("fehlt"):
            text += f"; nicht gefunden: {', '.join(idx['fehlt'][:4])}"
        if probleme:
            return {"punkt": "Bauplan", "ok": False, "text": "; ".join(probleme)}
        return {"punkt": "Bauplan", "ok": True, "text": text}
    if not braucht_bauplan(man):
        return None
    return {"punkt": "Bauplan", "ok": None,
            "text": "Bauplan fehlt – die Erzeuger-Skripte liegen nicht bei der Version "
                    "(MCP bauplan_ablegen bzw. bauplan_nachtragen)"}
