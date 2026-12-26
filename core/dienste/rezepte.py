"""Rezeptbuch (WB1): erprobte Bauweisen je Modellart als eigene Datensätze – wie Skills für die Modellbau-KI.

Ein Rezept ist ein Ordner ``<id>/`` mit
    rezept.json   id, titel, art, schlagwoerter, beschreibung, bausteine, budgets, parameter, tipps, version, autor,
                  herkunft, lizenz (Pflicht: id, titel, art, beschreibung)
    README.md     kurze Erklärung für Menschen
    vorlage.py    lauffähiges Beispiel-Bauskript (nur Bausteine)
    vorschau/     optional Bilder (*.png)
    status.json   nur bei eigenen/importierten Rezepten: freigabe (freigegeben | zu_pruefen | vorschlag), aktiv, herkunft

Orte (gleiche id: Projekt vor Werkstatt vor Mitgeliefert):
    mitgeliefert  ``programm/rezepte/<id>/`` (im Repo, nur allgemeine Rezepte, immer freigegeben)
    werkstatt     ``<werkstatt>/daten/rezepte/<id>/`` (eigene und importierte, für alle Projekte)
    projekt       ``<projekt>/rezepte/<id>/`` (projektbezogen), dazu ``<projekt>/rezepte/_vorbilder.json``

Die KI (MCP) sieht nur aktive, freigegebene Rezepte. ``anlegen`` von der KI ergibt einen Vorschlag; erst Timo gibt in
der App frei. Fremder Code (Import) wird nie ausgeführt – er steht auf „zu prüfen“, bis Timo ihn ansieht und freigibt.
Austausch über ``.knetrezept``-Dateien (ZIP mit ``knetrezept.json``: Format, Rezepte, sha256 je Datei).
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path

from core import pfade
from core.dienste import _datei as d

PROG = Path(__file__).resolve().parents[2]
ORTE = ("projekt", "werkstatt", "mitgeliefert")         # Vorrang bei gleicher id
ARTEN = {
    "figur": "Figur / Mensch",
    "baum": "Baum / Pflanze",
    "gebaeude": "Gebäude",
    "fahrzeug": "Fahrzeug",
    "bahn": "Gleis / Bahn",
    "kiste": "Kiste / Palette",
    "gehaeuse": "Gehäuse / Technik",
    "industrie": "Industrie / Stahlbau",
    "bauwerk": "Bauwerk / Mauer",
    "strecke": "Strecke / Straße",
    "sonstiges": "Sonstiges",
}
FREIGABEN = ("freigegeben", "zu_pruefen", "vorschlag")
PFLICHT = ("id", "titel", "art", "beschreibung")
FELDER = ("id", "titel", "art", "schlagwoerter", "beschreibung", "bausteine", "budgets", "parameter", "tipps",
          "version", "autor", "herkunft", "lizenz", "aufruf", "luecke")
DATEIEN = ("rezept.json", "README.md", "vorlage.py")
ENDUNG = ".knetrezept"
FORMAT = "knetrezept"
FORMAT_VERSION = 1
MAX_DATEI = 5 * 1024 * 1024
_ID = re.compile(r"^[a-z0-9][a-z0-9_]{1,62}$")


# ------------------------------------------------------------------------------------------------- Orte
def mitgeliefert_dir() -> Path:
    return PROG / "rezepte"


def werkstatt_dir() -> Path:
    return pfade.daten() / "rezepte"


def projekt_dir(projekt: str) -> Path:
    from core.dienste import projekte
    return projekte.projekt_pfad(projekt) / "rezepte"


def _ort_dir(ort: str, projekt: str | None = None) -> Path:
    if ort == "mitgeliefert":
        return mitgeliefert_dir()
    if ort == "werkstatt":
        return werkstatt_dir()
    if ort == "projekt":
        if not projekt:
            raise ValueError("Für den Ort „projekt“ fehlt das Projekt")
        return projekt_dir(projekt)
    raise ValueError(f"Unbekannter Ort: {ort} (mitgeliefert, werkstatt, projekt)")


def _mitgeliefert_aus() -> set[str]:
    return set(d.json_lesen(werkstatt_dir() / "_mitgeliefert_aus.json", []) or [])


def _status(ort: str, ordner: Path) -> dict:
    if ort == "mitgeliefert":
        return {"freigabe": "freigegeben", "aktiv": ordner.name not in _mitgeliefert_aus(),
                "herkunft": {"art": "mitgeliefert"}}
    st = d.json_lesen(ordner / "status.json", {}) or {}
    return {"freigabe": st.get("freigabe") if st.get("freigabe") in FREIGABEN else "zu_pruefen",
            "aktiv": st.get("aktiv", True) is not False, "herkunft": st.get("herkunft") or {"art": "eigen"},
            **({"geprueft": st["geprueft"]} if st.get("geprueft") else {})}


def _laden(ort: str, ordner: Path) -> dict | None:
    try:
        r = json.loads((ordner / "rezept.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(r, dict):
        return None
    r = {k: r[k] for k in FELDER if k in r}
    r["id"] = ordner.name
    st = _status(ort, ordner)
    bilder = sorted(str(p) for p in (ordner / "vorschau").glob("*.png")) if (ordner / "vorschau").is_dir() else []
    return {**r, "ort": ort, "pfad": str(ordner), "freigabe": st["freigabe"], "aktiv": st["aktiv"],
            "status_herkunft": st["herkunft"], "nutzbar": st["aktiv"] and st["freigabe"] == "freigegeben",
            "bilder": bilder, "hat_vorlage": (ordner / "vorlage.py").is_file()}


def _ordner_von(ort: str, projekt: str | None) -> list[Path]:
    try:
        basis = _ort_dir(ort, projekt)
    except (ValueError, FileNotFoundError):
        return []
    if not basis.is_dir():
        return []
    return sorted(p for p in basis.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))
                  and (p / "rezept.json").is_file())


def alle(projekt: str | None = None, mit_verdeckten: bool = False, nur_nutzbar: bool = False) -> list[dict]:
    """Alle Rezepte aller Orte. Gleiche id: Projekt vor Werkstatt vor Mitgeliefert; die verdeckten nur auf Wunsch
    (``verdeckt_von``). ``nur_nutzbar``: nur aktive, freigegebene – ein ungeprüfter Import verdeckt dann kein
    freigegebenes Rezept mit gleicher id."""
    gesehen: dict[str, dict] = {}
    out = []
    for ort in ORTE:
        if ort == "projekt" and not projekt:
            continue
        for o in _ordner_von(ort, projekt):
            r = _laden(ort, o)
            if r is None or (nur_nutzbar and not r["nutzbar"]):
                continue
            if r["id"] in gesehen:
                if mit_verdeckten:
                    out.append({**r, "verdeckt_von": gesehen[r["id"]]["ort"]})
                continue
            gesehen[r["id"]] = r
            out.append(r)
    out.sort(key=lambda r: (list(ARTEN).index(r.get("art")) if r.get("art") in ARTEN else 99, r.get("titel", "")))
    return out


def _text(r: dict) -> str:
    teile = [r.get("id", ""), r.get("titel", ""), r.get("art", ""), ARTEN.get(r.get("art", ""), ""),
             r.get("beschreibung", ""), " ".join(r.get("schlagwoerter") or []), " ".join(r.get("bausteine") or []),
             " ".join(r.get("tipps") or [])]
    return " ".join(str(t) for t in teile).lower()


def suchen(text: str = "", art: str | None = None, schlagwort: str | None = None, projekt: str | None = None,
           nur_nutzbar: bool = True) -> list[dict]:
    """Rezepte filtern (Art, Schlagwort) und nach Volltext ordnen. Ohne Text: alle (gefiltert).
    ``nur_nutzbar``: nur aktive, freigegebene (so sieht es die KI)."""
    worte = [w for w in re.split(r"\W+", (text or "").lower()) if len(w) > 1]
    out = []
    for r in alle(projekt, nur_nutzbar=nur_nutzbar):
        if art and r.get("art") != art:
            continue
        if schlagwort and schlagwort.lower() not in [s.lower() for s in r.get("schlagwoerter") or []]:
            continue
        if worte:
            t = _text(r)
            titel = (r.get("titel", "") + " " + " ".join(r.get("schlagwoerter") or [])).lower()
            punkte = sum(3 if w in titel else 1 for w in worte if w in t)
            if not punkte:
                continue
            r = {**r, "treffer": punkte}
        out.append(r)
    if worte:
        out.sort(key=lambda r: -r.get("treffer", 0))
    return out


def kurz(r: dict) -> dict:
    """Listeneintrag ohne lokale Pfade (für MCP)."""
    return {k: r[k] for k in ("id", "titel", "art", "schlagwoerter", "beschreibung", "bausteine", "budgets", "ort",
                              "freigabe", "aktiv", "luecke", "treffer") if k in r}


def finden(rid: str, projekt: str | None = None, ort: str | None = None, nur_nutzbar: bool = False) -> dict:
    for r in alle(projekt, mit_verdeckten=bool(ort), nur_nutzbar=nur_nutzbar):
        if r["id"] == rid and (ort is None or r["ort"] == ort):
            return r
    raise FileNotFoundError(f"Rezept „{rid}“ nicht gefunden")


def schlagwoerter(projekt: str | None = None) -> list[str]:
    return sorted({s for r in alle(projekt) for s in r.get("schlagwoerter") or []}, key=str.lower)


def bausteine_pfad() -> Path:
    return PROG / "werkzeuge" / "blender"


def holen(rid: str, projekt: str | None = None, fuer_ki: bool = True, ort: str | None = None) -> dict:
    """Ein Rezept vollständig: Metadaten, README, Vorlage-Code, Aufruf und Vorbilder (abgenommene Versionen).
    ``fuer_ki``: nur aktive, freigegebene Rezepte – sonst ``PermissionError``."""
    try:
        r = finden(rid, projekt, ort, nur_nutzbar=fuer_ki)
    except FileNotFoundError:
        if not fuer_ki:
            raise
        r = finden(rid, projekt, ort)            # gibt es, ist aber nicht nutzbar → sagen, warum
    if fuer_ki and not r["nutzbar"]:
        grund = "deaktiviert" if not r["aktiv"] else ("ein Vorschlag" if r["freigabe"] == "vorschlag"
                                                     else "noch nicht geprüft (Code aus fremder Quelle)")
        raise PermissionError(f"Rezept „{rid}“ ist {grund} – Timo gibt es in der App unter 🧠 Wissen → Rezepte frei.")
    o = Path(r["pfad"])
    out = dict(r)
    for name, schl in (("README.md", "readme"), ("vorlage.py", "vorlage")):
        try:
            out[schl] = (o / name).read_text(encoding="utf-8")
        except OSError:
            out[schl] = ""
    bp = bausteine_pfad()
    out["aufruf_lokal"] = (f'KNETOMATI_BAUSTEINE="{bp}" blender -b --factory-startup --python vorlage.py -- '
                           f'<ausgabeordner> [parameter.json]')
    out["vorbilder"] = vorbilder(rid, projekt) if projekt else []
    return out


# ------------------------------------------------------------------------------------------------- Prüfen
def pruefen_daten(daten: dict) -> list[str]:
    fehler = [f"{k} fehlt" for k in PFLICHT if not str(daten.get(k) or "").strip()]
    rid = str(daten.get("id") or "")
    if rid and not _ID.match(rid):
        fehler.append("id: nur a–z, 0–9 und _ (2–63 Zeichen, klein)")
    if daten.get("art") and daten["art"] not in ARTEN:
        fehler.append(f"art unbekannt: {daten['art']} ({', '.join(ARTEN)})")
    for k in ("schlagwoerter", "bausteine", "tipps"):
        if k in daten and not isinstance(daten[k], list):
            fehler.append(f"{k} muss eine Liste sein")
    if "budgets" in daten and not isinstance(daten["budgets"], dict):
        fehler.append("budgets muss ein Objekt sein ({stufe: Dreiecke})")
    return fehler


_PRIVAT = [
    (re.compile(r"(?<![\w.])/(?:home|media|Users|mnt|run/media)/[^\s\"'/]+"), "privater Pfad"),
    (re.compile(r"[A-Za-z]:\\\\?Users\\\\?[^\s\"'\\]+"), "privater Pfad (Windows)"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "E-Mail-Adresse"),
]


def private_hinweise(text: str, projektnamen=()) -> list[str]:
    """Was in einem Text nicht nach außen gehört: private Pfade, E-Mails, Namen eigener Projekte."""
    out = []
    for rx, was in _PRIVAT:
        for m in rx.finditer(text or ""):
            out.append(f"{was}: {m.group(0)[:60]}")
    tl = (text or "").lower()
    for n in projektnamen:
        if n and len(n) >= 3 and re.search(r"(?<![a-z0-9])" + re.escape(n.lower()) + r"(?![a-z0-9])", tl):
            out.append(f"Projektname: {n}")
    return list(dict.fromkeys(out))


def _projektnamen() -> list[str]:
    try:
        from core.dienste import projekte
        namen = []
        for p in projekte.liste():
            namen += [str(p.get("id") or ""), str(p.get("name") or "")]
        return [n for n in dict.fromkeys(namen) if n]
    except Exception:  # noqa: BLE001
        return []


# ------------------------------------------------------------------------------------------------- Anlegen, Status
def _status_schreiben(ordner: Path, **felder) -> dict:
    st = d.json_lesen(ordner / "status.json", {}) or {}
    st.update(felder)
    d.json_schreiben(ordner / "status.json", st)
    return st


def anlegen(daten: dict, vorlage: str = "", readme: str = "", projekt: str | None = None, ort: str = "werkstatt",
            von: str = "ki", freigegeben: bool = False, ersetzen: bool = False) -> dict:
    """Eigenes Rezept anlegen (Werkstatt oder Projekt). Von der KI (``von="ki"``) immer als **Vorschlag** – erst Timo
    gibt in der App frei. ``freigegeben=True`` nur aus der App."""
    if ort not in ("werkstatt", "projekt"):
        raise ValueError("Eigene Rezepte liegen in der Werkstatt oder im Projekt (mitgeliefert ist nur das Repo)")
    daten = dict(daten or {})
    if not daten.get("id") and daten.get("titel"):
        daten["id"] = d.slug(str(daten["titel"]))[:60]
    fehler = pruefen_daten(daten)
    if fehler:
        raise ValueError("Rezept unvollständig: " + "; ".join(fehler))
    basis = _ort_dir(ort, projekt)
    o = basis / daten["id"]
    if o.exists():
        if not ersetzen:
            raise ValueError(f"Rezept „{daten['id']}“ gibt es dort schon (ersetzen=true überschreibt)")
        shutil.rmtree(o)
    o.mkdir(parents=True)
    daten.setdefault("version", 1)
    daten.setdefault("autor", "KI" if von == "ki" else "Timo")
    daten.setdefault("lizenz", "eigen")
    d.json_schreiben(o / "rezept.json", {k: daten[k] for k in FELDER if k in daten})
    d.schreiben(o / "README.md", readme or f"# {daten['titel']}\n\n{daten['beschreibung']}\n")
    if vorlage:
        d.schreiben(o / "vorlage.py", vorlage)
    frei = "freigegeben" if (freigegeben and von != "ki") else "vorschlag"
    _status_schreiben(o, freigabe=frei, aktiv=True, herkunft={"art": "ki_vorschlag" if von == "ki" else "eigen",
                                                               "von": von, "zeit": d.jetzt()})
    return _laden(ort, o)


def freigeben(rid: str, ort: str, projekt: str | None = None, wer: str = "Timo") -> dict:
    """Nur aus der App: Rezept (Vorschlag oder Import) für die KI nutzbar machen."""
    if ort == "mitgeliefert":
        return finden(rid, projekt, ort)
    o = _ort_dir(ort, projekt) / rid
    if not (o / "rezept.json").is_file():
        raise FileNotFoundError(f"Rezept „{rid}“ ({ort}) nicht gefunden")
    _status_schreiben(o, freigabe="freigegeben", geprueft={"von": wer, "zeit": d.jetzt()})
    return _laden(ort, o)


def aktiv_setzen(rid: str, ort: str, aktiv: bool, projekt: str | None = None) -> dict:
    if ort == "mitgeliefert":
        aus = _mitgeliefert_aus()
        (aus.discard if aktiv else aus.add)(rid)
        d.json_schreiben(werkstatt_dir() / "_mitgeliefert_aus.json", sorted(aus))
        return _laden(ort, mitgeliefert_dir() / rid)
    o = _ort_dir(ort, projekt) / rid
    if not (o / "rezept.json").is_file():
        raise FileNotFoundError(f"Rezept „{rid}“ ({ort}) nicht gefunden")
    _status_schreiben(o, aktiv=bool(aktiv))
    return _laden(ort, o)


def loeschen(rid: str, ort: str, projekt: str | None = None) -> Path:
    """Eigenes/importiertes Rezept entfernen (verschoben nach ``<werkstatt>/daten/rezepte/_geloescht/``).
    Mitgelieferte lassen sich nur deaktivieren."""
    if ort == "mitgeliefert":
        raise PermissionError("Mitgelieferte Rezepte lassen sich nicht löschen – nur deaktivieren.")
    o = _ort_dir(ort, projekt) / rid
    if not o.is_dir():
        raise FileNotFoundError(f"Rezept „{rid}“ ({ort}) nicht gefunden")
    ziel = werkstatt_dir() / "_geloescht" / f"{rid}_{d.jetzt().replace(':', '-')}"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(o), str(ziel))
    return ziel


# ------------------------------------------------------------------------------------------------- Vorbilder
def _vorbilder_datei(projekt: str) -> Path:
    return projekt_dir(projekt) / "_vorbilder.json"


def vorbild_eintragen(projekt: str, rezept: str, bereich: str, modell: str, version: int, notiz: str = "",
                      von: str = "") -> dict:
    """Eine gelungene Version als Vorbild eines Rezepts merken (Projekt, nicht im Repo)."""
    from core.dienste import projekte
    vd = projekte.version_pfad(projekt, bereich, modell, int(version))
    if not (vd / "manifest.json").is_file():
        raise FileNotFoundError(f"{modell} v{version}: keine abgelegte Version")
    liste = d.json_lesen(_vorbilder_datei(projekt), []) or []
    liste = [e for e in liste if not (e.get("rezept") == rezept and e.get("bereich") == bereich
                                      and e.get("modell") == modell and int(e.get("version", 0)) == int(version))]
    e = {"rezept": rezept, "bereich": bereich, "modell": modell, "version": int(version), "notiz": notiz,
         "zeit": d.jetzt(), **({"von": von} if von else {})}
    liste.append(e)
    d.json_schreiben(_vorbilder_datei(projekt), liste)
    return e


def vorbild_entfernen(projekt: str, rezept: str, bereich: str, modell: str, version: int) -> bool:
    liste = d.json_lesen(_vorbilder_datei(projekt), []) or []
    neu = [e for e in liste if not (e.get("rezept") == rezept and e.get("bereich") == bereich
                                    and e.get("modell") == modell and int(e.get("version", 0)) == int(version))]
    d.json_schreiben(_vorbilder_datei(projekt), neu)
    return len(neu) != len(liste)


def _vorbild_info(projekt: str, bereich: str, modell: str, n: int, notiz: str = "", quelle: str = "") -> dict | None:
    from core.dienste import bauplan, projekte
    try:
        vd = projekte.version_pfad(projekt, bereich, modell, int(n))
    except Exception:  # noqa: BLE001
        return None
    man = d.json_lesen(vd / "manifest.json", {}) or {}
    bilder = sorted(str(p) for p in (vd / "vorschau").glob("*.png")) if (vd / "vorschau").is_dir() else []
    idx = bauplan.lesen(vd) or {}
    return {"bereich": bereich, "modell": modell, "version": int(n), "status": man.get("status"),
            "dreiecke": man.get("dreiecke"), "notiz": notiz, "quelle": quelle, "bilder": bilder[:8],
            "bauplan": bool(idx), "skripte": [e.get("datei") for e in idx.get("dateien") or [] if e.get("datei")]}


def vorbilder(rezept: str, projekt: str, auto: bool = True) -> list[dict]:
    """Vorbilder eines Rezepts im Projekt: eingetragene (``_vorbilder.json``) und – mit ``auto`` – abgenommene
    Versionen, deren Bauplan dieses Rezept nennt (``erzeuger.json`` „rezept“)."""
    out, gesehen = [], set()
    try:
        liste = d.json_lesen(_vorbilder_datei(projekt), []) or []
    except Exception:  # noqa: BLE001
        liste = []
    for e in liste:
        if e.get("rezept") != rezept:
            continue
        i = _vorbild_info(projekt, e.get("bereich"), e.get("modell"), e.get("version", 0), e.get("notiz", ""),
                          "eingetragen")
        if i:
            out.append(i)
            gesehen.add((i["bereich"], i["modell"], i["version"]))
    if auto:
        try:
            from core.dienste import projekte
            basis = projekte.projekt_pfad(projekt) / "bereiche"
        except Exception:  # noqa: BLE001
            return out
        for idx in sorted(basis.glob("*/*/versionen/v*/erzeuger/erzeuger.json")):
            try:
                if json.loads(idx.read_text(encoding="utf-8")).get("rezept") != rezept:
                    continue
            except (OSError, ValueError):
                continue
            vd = idx.parent.parent
            k = (vd.parent.parent.parent.name, vd.parent.parent.name, int(vd.name[1:]))
            if k in gesehen:
                continue
            st = (d.json_lesen(vd / "manifest.json", {}) or {}).get("status")
            if st in ("abgenommen", "bereitgestellt"):
                i = _vorbild_info(projekt, *k, quelle="bauplan")
                if i:
                    out.append(i)
    return out


# ------------------------------------------------------------------------------------------------- Austausch
def _dateien_rezept(o: Path, mit_bildern: bool) -> list[Path]:
    out = [o / n for n in DATEIEN if (o / n).is_file()]
    if mit_bildern and (o / "vorschau").is_dir():
        out += sorted(p for p in (o / "vorschau").iterdir() if p.is_file() and p.suffix.lower() == ".png")
    return out


def export_pruefen(ids, projekt: str | None = None, mit_bildern: bool = True, mit_vorbildern: bool = False) -> dict:
    """Vor dem Export: was käme mit, und was gehört nicht nach außen (private Pfade, E-Mails, Projektnamen,
    Vorbilder aus Projekten)? Rückgabe {"rezepte": [...], "warnungen": [...]}."""
    namen = _projektnamen()
    warn, rez = [], []
    for rid in ids:
        r = finden(rid, projekt)
        o = Path(r["pfad"])
        rez.append({"id": rid, "titel": r.get("titel"), "ort": r["ort"],
                    "dateien": [p.relative_to(o).as_posix() for p in _dateien_rezept(o, mit_bildern)]})
        for p in _dateien_rezept(o, False):
            for h in private_hinweise(p.read_text(encoding="utf-8", errors="replace"), namen):
                warn.append(f"{rid}/{p.name}: {h}")
        if mit_vorbildern and projekt and vorbilder(rid, projekt):
            warn.append(f"{rid}: Vorbilder sind Bilder aus deinem Projekt – nur mitgeben, wenn sie raus dürfen")
    return {"rezepte": rez, "warnungen": warn}


def exportieren(ids, ziel, projekt: str | None = None, mit_bildern: bool = True, mit_vorbildern: bool = False,
                trotz_warnungen: bool = False) -> dict:
    """Rezepte als ``.knetrezept`` (ZIP) schreiben: ``knetrezept.json`` (Format, Rezepte, sha256 je Datei) und je
    Rezept ``<id>/rezept.json``, ``README.md``, ``vorlage.py`` (+ ``vorschau/``). Keine ``status.json``, keine
    Projektdaten. Vorbilder nur mit ``mit_vorbildern`` (dann nur Bilder als ``<id>/vorbilder/vorbild_<n>.png``).
    Gibt es Warnungen (``export_pruefen``), bricht der Export ohne ``trotz_warnungen`` ab (``ValueError``)."""
    ids = [str(i) for i in ids]
    if not ids:
        raise ValueError("Kein Rezept ausgewählt")
    pr = export_pruefen(ids, projekt, mit_bildern, mit_vorbildern)
    if pr["warnungen"] and not trotz_warnungen:
        raise ValueError("Export angehalten – bitte prüfen: " + " | ".join(pr["warnungen"][:8]))
    ziel = Path(ziel)
    if ziel.suffix != ENDUNG:
        ziel = ziel.with_name(ziel.name + ENDUNG)
    eintraege: list[tuple[str, bytes]] = []
    manifest = {"format": FORMAT, "format_version": FORMAT_VERSION, "erstellt": d.jetzt(), "programm": "Knet-O-MatI",
                "rezepte": []}
    for rid in ids:
        r = finden(rid, projekt)
        o = Path(r["pfad"])
        dateien = {}
        for p in _dateien_rezept(o, mit_bildern):
            b = p.read_bytes()
            rel = f"{rid}/{p.relative_to(o).as_posix()}"
            eintraege.append((rel, b))
            dateien[rel] = hashlib.sha256(b).hexdigest()
        if mit_vorbildern and projekt:
            k = 0
            for v in vorbilder(rid, projekt):
                for bild in v["bilder"][:2]:
                    k += 1
                    b = Path(bild).read_bytes()
                    rel = f"{rid}/vorbilder/vorbild_{k}.png"
                    eintraege.append((rel, b))
                    dateien[rel] = hashlib.sha256(b).hexdigest()
        manifest["rezepte"].append({"id": rid, "titel": r.get("titel"), "art": r.get("art"),
                                    "version": r.get("version"), "dateien": dateien})
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_name(".tmp_" + ziel.name)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("knetrezept.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for rel, b in eintraege:
            zf.writestr(rel, b)
    tmp.replace(ziel)
    return {"datei": str(ziel), "rezepte": ids, "warnungen": pr["warnungen"]}


def datei_lesen(datei) -> dict:
    """Eine ``.knetrezept``-Datei prüfen (ohne etwas auszuführen oder abzulegen): Manifest, Prüfsummen, Pfade.
    Rückgabe {"rezepte": [{id, titel, art, dateien, vorlage}], "fehler": [...]}."""
    fehler, rez = [], []
    try:
        zf = zipfile.ZipFile(datei)
    except (OSError, zipfile.BadZipFile) as e:
        return {"rezepte": [], "fehler": [f"keine gültige Rezeptdatei: {e}"]}
    with zf:
        namen = set(zf.namelist())
        if "knetrezept.json" not in namen:
            return {"rezepte": [], "fehler": ["knetrezept.json fehlt"]}
        try:
            man = json.loads(zf.read("knetrezept.json"))
        except ValueError:
            return {"rezepte": [], "fehler": ["knetrezept.json ist kein gültiges JSON"]}
        if man.get("format") != FORMAT:
            fehler.append(f"falsches Format: {man.get('format')}")
        for e in man.get("rezepte") or []:
            rid = str(e.get("id") or "")
            if not _ID.match(rid):
                fehler.append(f"ungültige id: {rid!r}")
                continue
            ok = True
            for rel, sha in (e.get("dateien") or {}).items():
                if not rel.startswith(rid + "/") or ".." in Path(rel).parts or rel.startswith("/"):
                    fehler.append(f"{rid}: unerlaubter Pfad {rel}")
                    ok = False
                    continue
                if rel not in namen:
                    fehler.append(f"{rid}: {rel} fehlt")
                    ok = False
                    continue
                info = zf.getinfo(rel)
                if info.file_size > MAX_DATEI:
                    fehler.append(f"{rid}: {rel} zu groß")
                    ok = False
                    continue
                if hashlib.sha256(zf.read(rel)).hexdigest() != sha:
                    fehler.append(f"{rid}: Prüfsumme von {rel} passt nicht")
                    ok = False
            if f"{rid}/rezept.json" not in (e.get("dateien") or {}):
                fehler.append(f"{rid}: rezept.json fehlt")
                ok = False
            if ok:
                try:
                    daten = json.loads(zf.read(f"{rid}/rezept.json"))
                except ValueError:
                    fehler.append(f"{rid}: rezept.json ist kein gültiges JSON")
                    continue
                f2 = pruefen_daten({**daten, "id": rid})
                if f2:
                    fehler.append(f"{rid}: " + "; ".join(f2))
                    continue
                vorlage = zf.read(f"{rid}/vorlage.py").decode("utf-8", "replace") if f"{rid}/vorlage.py" in namen else ""
                rez.append({"id": rid, "titel": daten.get("titel"), "art": daten.get("art"),
                            "dateien": sorted(e["dateien"]), "vorlage": vorlage})
    return {"rezepte": rez, "fehler": fehler, "format_version": man.get("format_version")}


def importieren(datei, ort: str = "werkstatt", projekt: str | None = None) -> dict:
    """``.knetrezept`` einlesen und ablegen. Fremder Code wird NIE ausgeführt: jedes Rezept steht danach auf
    „zu_pruefen“ (für die KI unsichtbar), bis Timo es in der App ansieht und freigibt. Gibt es die id am Zielort
    schon, bekommt das importierte Rezept eine neue id (``<id>_import``…). Fehlerhafte Dateien → ``ValueError``."""
    if ort not in ("werkstatt", "projekt"):
        raise ValueError("Importierte Rezepte liegen in der Werkstatt oder im Projekt")
    info = datei_lesen(datei)
    if info["fehler"]:
        raise ValueError("Rezeptdatei abgelehnt: " + " | ".join(info["fehler"][:6]))
    if not info["rezepte"]:
        raise ValueError("Die Rezeptdatei enthält kein Rezept")
    basis = _ort_dir(ort, projekt)
    basis.mkdir(parents=True, exist_ok=True)
    sha_datei = hashlib.sha256(Path(datei).read_bytes()).hexdigest()
    ergebnis = []
    with zipfile.ZipFile(datei) as zf:
        for e in info["rezepte"]:
            rid = e["id"]
            neu = d.eindeutig(rid + "_import", lambda k: (basis / k).exists()) if (basis / rid).exists() else rid
            o = basis / neu
            o.mkdir(parents=True)
            for rel in e["dateien"]:
                teil = rel.split("/", 1)[1]
                ziel = (o / teil).resolve()
                if not str(ziel).startswith(str(o.resolve())):
                    continue
                ziel.parent.mkdir(parents=True, exist_ok=True)
                ziel.write_bytes(zf.read(rel))
            if neu != rid:
                r = d.json_lesen(o / "rezept.json", {})
                r["id"] = neu
                d.json_schreiben(o / "rezept.json", r)
            _status_schreiben(o, freigabe="zu_pruefen", aktiv=True,
                              herkunft={"art": "import", "datei": Path(datei).name, "sha256": sha_datei,
                                        "zeit": d.jetzt(), **({"alte_id": rid} if neu != rid else {})})
            ergebnis.append({"id": neu, "titel": e["titel"], "ort": ort, "freigabe": "zu_pruefen",
                             "hat_code": bool(e["vorlage"].strip())})
    return {"rezepte": ergebnis,
            "hinweis": "Code aus fremder Quelle – vor Nutzung ansehen. Erst nach der Freigabe nutzt die KI das Rezept."}

