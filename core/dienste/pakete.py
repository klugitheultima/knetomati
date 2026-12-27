"""Lieferpakete: eine bereitgestellte Lieferung als ZIP mit Paketbeschreibung ``paket.json``.

Eine Lieferung (``<Projekt>/lieferungen/<modell>_v<n>/``) ist mehr als ein Modell: Detailstufen, Varianten, Beilagen
(zustaende.json, grundriss.json …), Texturen, Vorschaubilder, manifest.json und pruefsummen.sha256. Dieses Modul packt
sie in eine Datei ``<Projekt>/lieferungen/<modell>_v<n>.zip`` – deterministisch (feste Reihenfolge, feste Zeitstempel,
feste Rechte), damit gleiche Inhalte gleiche Prüfsummen ergeben – und exportiert einzelne Pakete, eine Auswahl oder
„alle bereitgestellten (neueste Version je Modell)“, wahlweise als ein Sammel-ZIP. Format: planung/technik/pakete.md.

Aufbau eines Pakets::

    <modell>_v<n>/paket.json        Paketbeschreibung (ohne private Pfade)
    <modell>_v<n>/modell.glb …      alle Dateien der Lieferung, Pfade relativ

Sammel-ZIP: ``paket.json`` (Art „sammlung“) im Wurzelordner, darunter je Lieferung ein Unterordner wie oben.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
import tomllib
import zipfile
from pathlib import Path

from core.dienste import _datei as d

FORMAT = "knetomati-paket"
FORMAT_VERSION = 1
PROGRAMM = "Knet-O-MatI"
ZIP_ZEIT = (1980, 1, 1, 0, 0, 0)          # fester Zeitstempel aller Einträge (frühester, den ZIP kennt)
ZIP_RECHTE = 0o100644 << 16               # normale Datei, rw-r--r--
BILD = (".png", ".jpg", ".jpeg", ".webp", ".ktx2", ".exr", ".tga", ".bmp")
TON = (".wav", ".ogg", ".mp3", ".flac", ".opus")
_GLB = re.compile(r"^modell(?:_(?P<var>(?!lod\d+\.glb$).+?))?(?:_lod(?P<lod>\d+))?\.glb$")
_NAME = re.compile(r"^(?P<modell>.+)_v(?P<n>\d+)$")


# ---------------------------------------------------------------------------------------------- Grundlagen
def programm_version() -> str:
    p = Path(__file__).resolve().parents[2] / "VERSION"
    try:
        return p.read_text(encoding="utf-8").strip() or "0"
    except OSError:
        return "0"


def _lieferungen_dir(projekt: str) -> Path:
    from core.dienste import projekte
    return projekte.projekt_pfad(projekt) / "lieferungen"


def lieferung_pfad(projekt: str, modell: str, version: int) -> Path:
    return _lieferungen_dir(projekt) / f"{modell}_v{int(version)}"


def zip_pfad(projekt: str, modell: str, version: int) -> Path:
    """Ort des Pakets: neben dem Lieferungsordner, ``lieferungen/<modell>_v<n>.zip``."""
    return _lieferungen_dir(projekt) / f"{modell}_v{int(version)}.zip"


def _sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ---------------------------------------------------------------------------------------------- Einstellung
def automatisch(projekt: str) -> bool:
    """Beim Bereitstellen automatisch das ZIP mit erzeugen? (``projekt.toml`` → ``[pakete] automatisch``, Standard an)."""
    from core.dienste import projekte
    try:
        return bool(projekte.lade(projekt).get("pakete", {}).get("automatisch", True))
    except (OSError, tomllib.TOMLDecodeError):
        return True


def automatisch_setzen(projekt: str, an: bool) -> bool:
    from core.dienste import projekte
    t = projekte.lade(projekt)
    t["pakete"] = {**t.get("pakete", {}), "automatisch": bool(an)}
    d.schreiben(projekte.projekt_pfad(projekt) / "projekt.toml", d.toml_text(t))
    return bool(an)


# ---------------------------------------------------------------------------------------------- Beschreibung
def datei_art(rel: str) -> dict:
    """Art einer Datei der Lieferung (relativer Pfad mit „/“): glb (rolle nah|lod|variante, stufe, variante), beilage,
    textur, vorschau, manifest, bericht, pruefsummen, sonstiges."""
    teile = rel.split("/")
    name, low = teile[-1], teile[-1].lower()
    if len(teile) == 1:
        m = _GLB.match(name)
        if m:
            stufe, var = int(m.group("lod") or 0), m.group("var")
            rolle = "variante" if var else ("lod" if stufe else "nah")
            return {"art": "glb", "rolle": rolle, "stufe": stufe, "variante": var}
        if name == "manifest.json":
            return {"art": "manifest"}
        if name == "bericht.md":
            return {"art": "bericht"}
        if name == "pruefsummen.sha256":
            return {"art": "pruefsummen"}
        if low.endswith(".glb"):
            return {"art": "glb", "rolle": "sonstiges", "stufe": 0, "variante": None}
    if teile[0] == "vorschau":
        return {"art": "vorschau"}
    if teile[0] in ("beilagen", "texturen"):
        if low.endswith(BILD):
            return {"art": "vorschau" if "vorschau" in low else "textur"}
        return {"art": "beilage"}
    if low.endswith(TON):                     # AU1: Tondatei einer Ton-Lieferung (Pfad aus dem Projektprofil)
        return {"art": "ton"}
    if low.endswith(BILD):
        return {"art": "textur"}
    return {"art": "sonstiges"}


def _beilage_schema(pfad: Path) -> dict:
    """Schema einer JSON-Beilage: Name (Dateiname ohne .json) und ``format`` aus dem Inhalt, falls vorhanden."""
    out = {"schema": pfad.stem}
    if pfad.suffix.lower() == ".json":
        try:
            daten = json.loads(pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            out["lesbar"] = False
            return out
        if isinstance(daten, dict):
            for k in ("format", "version", "$schema"):
                if k in daten and isinstance(daten[k], (str, int, float)):
                    out["format"] = daten[k]
                    break
    return out


def _dateien(ordner: Path) -> list[str]:
    """Alle Dateien eines Lieferungsordners, relativ, sortiert (Byte-Reihenfolge des UTF-8-Namens)."""
    rel = [p.relative_to(ordner).as_posix() for p in ordner.rglob("*")
           if p.is_file() and not p.name.startswith(".") and p.name != "paket.json"]
    return sorted(rel, key=lambda s: s.encode("utf-8"))


def _modell_finden(projekt: str, modell: str) -> tuple[str | None, dict]:
    """(bereich_id, modell.json) des Modells im Projekt – oder (None, {})."""
    from core.dienste import projekte
    wurzel = projekte.projekt_pfad(projekt) / "bereiche"
    if wurzel.is_dir():
        for b in sorted(wurzel.iterdir()):
            mj = b / modell / "modell.json"
            if mj.is_file():
                return b.name, d.json_lesen(mj, {}) or {}
    return None, {}


def _credits(projekt: str, modell: str, version: int) -> list[str]:
    """Der Block „- <modell> v<n>: …“ aus CREDITS.md des Projekts (Zeilen ohne Einrückung des Kopfs)."""
    from core.dienste import projekte
    p = projekte.projekt_pfad(projekt) / "CREDITS.md"
    if not p.is_file():
        return []
    kopf = f"- {modell} v{int(version)}:"
    out, drin = [], False
    for z in p.read_text(encoding="utf-8").splitlines():
        if z.startswith(kopf):
            out, drin = [z[2:].strip()], True        # bei mehrfachem Eintrag gilt der letzte
        elif drin and z.startswith("  ") and z.strip():
            out.append(z.rstrip())
        elif drin:
            drin = False
    return out


def _lizenz(projekt: str, man: dict, bereich: str | None, modell: str) -> dict:
    from core.dienste import lizenzen, projekte
    lic = man.get("lizenz") or {}
    md = projekte.modell_pfad(projekt, bereich, modell) if bereich else None
    try:
        z = lizenzen.zusammenfassung(lic, md)
    except Exception:  # noqa: BLE001  – Lizenzlage nie am Paketbau scheitern lassen
        z = {"stufe": "unklar", "kurz": "", "text": "", "eintraege": []}
    out = {"art": lic.get("art") or (z["eintraege"][0]["art"] if z.get("eintraege") else "unklar"),
           "stufe": z.get("stufe"), "kurz": z.get("kurz"), "text": z.get("text")}
    for k in ("urheber", "quelle_url"):
        if lic.get(k):
            out[k] = lic[k]
    if lic.get("hinweise"):
        out["hinweise"] = list(lic["hinweise"])
    quellen = [{k: q.get(k) for k in ("datei", "art", "urheber", "quelle_url") if q.get(k)}
               for q in (lizenzen.aus_quellen(md) if md else [])]
    if quellen:
        out["quelldateien"] = quellen
    return out


def beschreibung(projekt: str, modell: str, version: int) -> dict:
    """``paket.json`` einer Lieferung (nur relative Pfade, keine Rechner-Pfade)."""
    from core.dienste import projekte
    ordner = lieferung_pfad(projekt, modell, version)
    if not ordner.is_dir():
        raise FileNotFoundError(f"Lieferung {ordner.name} gibt es nicht (erst abnehmen und bereitstellen)")
    man = d.json_lesen(ordner / "manifest.json", {}) or {}
    bereich, mj = _modell_finden(projekt, modell)
    try:
        pname = projekte.lade(projekt).get("projekt", {}).get("name", projekt)
    except OSError:
        pname = projekt
    dateien, stufen, varianten, beilagen = [], set(), set(), []
    for rel in _dateien(ordner):
        p = ordner / rel
        e = {"pfad": rel, **datei_art(rel), "groesse": p.stat().st_size, "sha256": d.sha256_datei(p)}
        if e["art"] == "glb":
            if e["rolle"] in ("nah", "lod"):
                stufen.add(e["stufe"])
            elif e["rolle"] == "variante":
                varianten.add(e["variante"])
        if e["art"] == "beilage":
            e.update(_beilage_schema(p))
            beilagen.append({k: e[k] for k in ("pfad", "schema", "format") if k in e})
        dateien.append(e)
    out = {"format": FORMAT, "format_version": FORMAT_VERSION, "art": "lieferung",
           "programm": {"name": PROGRAMM, "version": programm_version()},
           "projekt": {"id": projekt, "name": pname},
           "modell": {"id": modell, "name": mj.get("name") or modell, **({"bereich": bereich} if bereich else {})},
           "version": int(version), "lieferung": ordner.name,
           "zeit": man.get("erstellt") or None,
           "detailstufen": sorted(stufen), "varianten": sorted(varianten),
           "beilagen": beilagen}
    if man.get("vorab"):                    # VL1: vorläufige Fassung – das Spiel weiß, dass weitere folgen
        from core.dienste.lieferung import VORAB_HINWEIS
        out["vorab"] = True
        out["vorab_hinweis"] = man.get("vorab_hinweis") or VORAB_HINWEIS
    z = ordner / "beilagen" / "zustaende.json"
    if z.is_file():
        zd = d.json_lesen(z, {}) or {}
        out["zustaende"] = {"format": zd.get("format"),
                            "namen": [s.get("name") for s in zd.get("zustaende", []) if isinstance(s, dict)]}
    if man.get("ton") and isinstance(man.get("lieferung"), dict):      # AU1: Ton-Lieferung (core/dienste/ton.py)
        out["ton"] = {k: man.get(k) for k in ("ton", "art", "klasse", "rolle", "line_id", "sprache", "untertitel",
                                              "titel", "bpm", "schleife", "bezug") if man.get(k) not in (None, "")}
        out["ton"]["datei"] = man["lieferung"].get("datei")
        out["ton"]["messung"] = man["lieferung"].get("messung")
        out["lizenz"] = dict(man.get("nutzungsrechte") or {"art": "unklar"})
    else:
        out["lizenz"] = _lizenz(projekt, man, bereich, modell)
    out["credits"] = _credits(projekt, modell, version)
    out["dateien"] = dateien
    out["summe"] = {"dateien": len(dateien), "bytes": sum(e["groesse"] for e in dateien)}
    return out


def _json_bytes(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


# ---------------------------------------------------------------------------------------------- ZIP schreiben
def _eintrag(zf: zipfile.ZipFile, name: str, daten: bytes | Path):
    info = zipfile.ZipInfo(name, date_time=ZIP_ZEIT)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = ZIP_RECHTE
    if isinstance(daten, Path):
        with open(daten, "rb") as quelle, zf.open(info, "w") as ziel:
            shutil.copyfileobj(quelle, ziel, 1 << 20)
    else:
        zf.writestr(info, daten, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)


def _lieferung_in_zip(zf: zipfile.ZipFile, projekt: str, modell: str, version: int, praefix: str) -> dict:
    besch = beschreibung(projekt, modell, version)
    ordner = lieferung_pfad(projekt, modell, version)
    _eintrag(zf, f"{praefix}paket.json", _json_bytes(besch))
    for e in besch["dateien"]:
        _eintrag(zf, praefix + e["pfad"], ordner / e["pfad"])
    return besch


_SPERREN: dict[str, threading.Lock] = {}
_SPERREN_SCHUTZ = threading.Lock()
_IN_ARBEIT: set[str] = set()               # AB1: ``.tmp``-Dateien, die gerade (z. B. im Hintergrund) geschrieben werden


def _sperre(ziel: Path) -> threading.Lock:
    """Eine Sperre je ZIP-Datei: das Bereitstellen baut das ZIP im Hintergrund (AB1); ein gleichzeitiger Export oder
    ein Löschen derselben Datei wartet, statt in dieselbe ``.tmp`` zu schreiben."""
    with _SPERREN_SCHUTZ:
        return _SPERREN.setdefault(str(ziel), threading.Lock())


def _zip_schreiben(ziel: Path, fuellen) -> Path:
    """Atomar: erst ``.tmp``, dann ersetzen. ``fuellen(zf)`` legt die Einträge an."""
    ziel = Path(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_name(ziel.name + ".tmp")
    with _sperre(ziel):
        _IN_ARBEIT.add(str(tmp))
        try:
            # compresslevel gilt für Einträge, die per zf.open(info, "w") geschrieben werden
            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
                fuellen(zf)
            tmp.replace(ziel)
        finally:
            _IN_ARBEIT.discard(str(tmp))
            if tmp.exists():
                tmp.unlink()
    return ziel


def paket_bauen(projekt: str, modell: str, version: int) -> Path:
    """Baut ``lieferungen/<modell>_v<n>.zip`` aus der Lieferung (überschreibt ein vorhandenes)."""
    name = f"{modell}_v{int(version)}"
    return _zip_schreiben(zip_pfad(projekt, modell, version),
                          lambda zf: _lieferung_in_zip(zf, projekt, modell, version, name + "/"))


def _aktuell(projekt: str, modell: str, version: int) -> bool:
    """Ist das vorhandene ZIP jünger als alle Dateien der Lieferung?"""
    z, ordner = zip_pfad(projekt, modell, version), lieferung_pfad(projekt, modell, version)
    if not z.is_file() or not ordner.is_dir():
        return False
    t = z.stat().st_mtime
    return all(p.stat().st_mtime <= t for p in ordner.rglob("*") if p.is_file())


def paket_sicherstellen(projekt: str, modell: str, version: int) -> Path:
    """Vorhandenes, aktuelles ZIP nehmen – sonst neu bauen."""
    if _aktuell(projekt, modell, version):
        return zip_pfad(projekt, modell, version)
    return paket_bauen(projekt, modell, version)


# ---------------------------------------------------------------------------------------------- Aufräumen / Haken
def entfernen(projekt: str, modell: str, version: int) -> bool:
    """ZIP einer Lieferung löschen (z. B. beim Zurücknehmen der Abnahme). True, wenn eins da war."""
    try:
        z = zip_pfad(projekt, modell, version)
    except FileNotFoundError:
        return False
    with _sperre(z):
        if z.is_file():
            z.unlink()
            return True
    return False


def aufraeumen(projekt: str) -> list[str]:
    """Löscht Pakete ohne zugehörigen Lieferungsordner (z. B. nach Zurücknehmen oder Papierkorb) und Reste von ``.tmp``."""
    w = _lieferungen_dir(projekt)
    weg = []
    if w.is_dir():
        for p in sorted(w.iterdir()):
            if str(p) in _IN_ARBEIT:               # AB1: wird gerade geschrieben (Hintergrund) – nicht wegräumen
                continue
            if p.is_file() and (p.name.endswith(".zip.tmp") or (p.suffix == ".zip" and not (w / p.stem).is_dir())):
                p.unlink()
                weg.append(p.name)
    return weg


def nach_bereitstellen(projekt: str, modell: str, version: int) -> Path | None:
    """Haken für ``lieferung.bereitstellen``: altes ZIP weg; bei Einstellung „automatisch“ (Standard) neu bauen.
    Wirft nie – ein Paketfehler darf das Bereitstellen nicht verhindern."""
    try:
        entfernen(projekt, modell, version)
        if automatisch(projekt):
            return paket_bauen(projekt, modell, version)
    except Exception as e:  # noqa: BLE001
        import sys
        print(f"Paket für {modell}_v{version} nicht gebaut: {type(e).__name__}: {e}", file=sys.stderr)
    return None


# ---------------------------------------------------------------------------------------------- Liste / Auswahl
def liste(projekt: str) -> list[dict]:
    """Lieferungen des Projekts mit Paketstand: [{name, modell, version, paket (Dateiname|None), aktuell, neueste}]."""
    from core.dienste import lieferung
    aufraeumen(projekt)
    out = lieferung.liste(projekt)
    neueste = {}
    for e in out:
        if e.get("version") is not None:
            neueste[e["modell"]] = max(neueste.get(e["modell"], 0), e["version"])
    for e in out:
        e.pop("pfad", None)                        # keine Rechner-Pfade nach außen
        z = zip_pfad(projekt, e["modell"], e["version"]) if e.get("version") is not None else None
        e["paket"] = z.name if z is not None and z.is_file() else None
        e["paket_groesse"] = z.stat().st_size if e["paket"] else 0
        e["aktuell"] = bool(e["paket"]) and _aktuell(projekt, e["modell"], e["version"])
        e["neueste"] = e.get("version") == neueste.get(e["modell"])
    return out


def _auswahl(auswahl, projekt: str | None) -> list[tuple[str, str, int]]:
    """Auswahl → [(projekt, modell, version)]. Erlaubt: "alle" (neueste Version je Modell, braucht ``projekt``),
    "alle_versionen", eine Liste aus {projekt?, modell, version} oder Namen „<modell>_v<n>“."""
    from core.dienste import lieferung
    if isinstance(auswahl, str) and auswahl in ("alle", "alle_versionen"):
        if not projekt:
            raise ValueError("Für „alle“ fehlt das Projekt")
        l = [e for e in lieferung.liste(projekt) if e.get("version") is not None]
        if auswahl == "alle":
            beste = {}
            for e in l:
                if e["version"] > beste.get(e["modell"], {"version": -1})["version"]:
                    beste[e["modell"]] = e
            l = list(beste.values())
        out = [(projekt, e["modell"], e["version"]) for e in l]
    else:
        if isinstance(auswahl, (str, dict)):
            auswahl = [auswahl]
        out = []
        for a in auswahl or []:
            if isinstance(a, str):
                m = _NAME.match(a)
                if not m or not projekt:
                    raise ValueError(f"Unklare Auswahl „{a}“ (erwartet <modell>_v<n> und ein Projekt)")
                out.append((projekt, m.group("modell"), int(m.group("n"))))
            else:
                p = a.get("projekt") or projekt
                if not p or not a.get("modell") or a.get("version") is None:
                    raise ValueError(f"Unvollständige Auswahl: {a}")
                out.append((p, a["modell"], int(a["version"])))
    out = sorted(dict.fromkeys(out), key=lambda t: (t[0], t[1], t[2]))
    if not out:
        raise ValueError("Keine Lieferung ausgewählt")
    return out


def pakete_exportieren(auswahl, ziel_ordner, projekt: str | None = None, sammel: bool = False,
                       name: str | None = None) -> dict:
    """Exportiert Pakete in ``ziel_ordner``: je Lieferung ein ZIP (aus ``lieferungen/`` übernommen, bei Bedarf gebaut)
    oder mit ``sammel=True`` ein Sammel-ZIP mit Unterordnern und Gesamt-``paket.json``.
    Rückgabe {"dateien": [Pfade], "pakete": [Namen], "sammel": bool}."""
    gew = _auswahl(auswahl, projekt)
    ziel = Path(ziel_ordner).expanduser()
    ziel.mkdir(parents=True, exist_ok=True)
    for p in {t[0] for t in gew}:
        aufraeumen(p)
    namen = [f"{m}_v{n}" for _, m, n in gew]
    if not sammel:
        dateien = []
        for p, m, n in gew:
            z = paket_sicherstellen(p, m, n)
            dateien.append(str(d.kopieren(z, ziel / z.name)))
        return {"dateien": dateien, "pakete": namen, "sammel": False}
    projekte_ = sorted({t[0] for t in gew})
    mehrere = len(projekte_) > 1
    dateiname = (name or (f"{projekte_[0]}_pakete" if not mehrere else "pakete")).removesuffix(".zip") + ".zip"

    def fuellen(zf):
        inhalt = []
        for p, m, n in gew:
            ordner = (f"{p}/" if mehrere else "") + f"{m}_v{n}/"
            b = _lieferung_in_zip(zf, p, m, n, ordner)
            inhalt.append({"ordner": ordner.rstrip("/"), "projekt": p, "modell": m, "version": n,
                           "paket_json_sha256": _sha_bytes(_json_bytes(b)),
                           "dateien": b["summe"]["dateien"], "bytes": b["summe"]["bytes"],
                           "lizenz": b["lizenz"].get("art")})
        gesamt = {"format": FORMAT, "format_version": FORMAT_VERSION, "art": "sammlung",
                  "programm": {"name": PROGRAMM, "version": programm_version()},
                  "projekte": projekte_, "pakete": inhalt,
                  "summe": {"pakete": len(inhalt), "dateien": sum(i["dateien"] for i in inhalt),
                            "bytes": sum(i["bytes"] for i in inhalt)}}
        _eintrag(zf, "paket.json", _json_bytes(gesamt))
    z = _zip_schreiben(ziel / dateiname, fuellen)
    return {"dateien": [str(z)], "pakete": namen, "sammel": True}


# ---------------------------------------------------------------------------------------------- Prüfen
def _hinweis_private_pfade(text: str) -> bool:
    heim = str(Path.home())
    return (len(heim) > 1 and heim in text) or bool(re.search(r"(?<![\w.])/(home|media|Users)/[^/\s\"]+/", text))


def paket_pruefen(zip_datei) -> dict:
    """Prüft ein Paket oder Sammel-ZIP: lesbar, paket.json vorhanden, jede Datei da mit Größe und sha256, keine
    unbeschriebenen Dateien, Pflichtteile (modell.glb, manifest.json), pruefsummen.sha256 stimmig.
    Rückgabe {"ok", "art", "pakete": [{ordner, ok, fehler, hinweise, dateien}], "fehler", "hinweise"}."""
    pfad = Path(zip_datei).expanduser()
    erg = {"ok": False, "datei": pfad.name, "art": None, "pakete": [], "fehler": [], "hinweise": []}
    if not pfad.is_file():
        erg["fehler"].append("Datei nicht gefunden")
        return erg
    try:
        zf = zipfile.ZipFile(pfad)
    except zipfile.BadZipFile:
        erg["fehler"].append("Keine gültige ZIP-Datei")
        return erg
    with zf:
        kaputt = zf.testzip()
        if kaputt:
            erg["fehler"].append(f"Beschädigter Eintrag: {kaputt}")
        namen = {i.filename for i in zf.infolist() if not i.is_dir()}
        for n in sorted(namen):
            if n.startswith("/") or ".." in n.split("/"):
                erg["fehler"].append(f"Unsicherer Pfad im ZIP: {n}")
        ordner = []
        if "paket.json" in namen:
            try:
                g = json.loads(zf.read("paket.json"))
            except ValueError:
                erg["fehler"].append("paket.json (Sammlung) ist kein gültiges JSON")
                g = {}
            erg["art"] = g.get("art") or "sammlung"
            for i in g.get("pakete", []):
                o = i.get("ordner", "")
                ordner.append(o)
                if f"{o}/paket.json" in namen and i.get("paket_json_sha256") \
                        and _sha_bytes(zf.read(f"{o}/paket.json")) != i["paket_json_sha256"]:
                    erg["fehler"].append(f"{o}/paket.json passt nicht zur Gesamtbeschreibung")
            if not g.get("pakete"):
                erg["fehler"].append("Sammlung ohne Pakete")
        else:
            ordner = sorted(n[:-len("/paket.json")] for n in namen if n.endswith("/paket.json") and n.count("/") == 1)
            erg["art"] = "lieferung" if len(ordner) == 1 else ("sammlung" if ordner else None)
            if not ordner:
                erg["fehler"].append("Keine paket.json gefunden – kein Knet-O-MatI-Paket")
        beschrieben = {"paket.json"} if "paket.json" in namen else set()
        for o in ordner:
            pe = _pruefe_eines(zf, namen, o)
            beschrieben |= pe.pop("_beschrieben")
            erg["pakete"].append(pe)
        fremd = sorted(namen - beschrieben)
        for n in fremd:
            erg["fehler"].append(f"Nicht beschriebene Datei: {n}")
    erg["ok"] = not erg["fehler"] and bool(erg["pakete"]) and all(p["ok"] for p in erg["pakete"])
    return erg


def _pruefe_eines(zf: zipfile.ZipFile, namen: set, ordner: str) -> dict:
    pre = f"{ordner}/" if ordner else ""
    out = {"ordner": ordner, "ok": False, "fehler": [], "hinweise": [], "dateien": 0, "_beschrieben": set()}
    if pre + "paket.json" not in namen:
        out["fehler"].append("paket.json fehlt")
        return out
    out["_beschrieben"].add(pre + "paket.json")
    roh = zf.read(pre + "paket.json")
    try:
        b = json.loads(roh)
    except ValueError:
        out["fehler"].append("paket.json ist kein gültiges JSON")
        return out
    if b.get("format") != FORMAT:
        out["fehler"].append(f"Unbekanntes Format: {b.get('format')}")
    if int(b.get("format_version") or 0) > FORMAT_VERSION:
        out["hinweise"].append(f"Neueres Paketformat {b.get('format_version')} – Prüfung nach Format {FORMAT_VERSION}")
    if _hinweis_private_pfade(roh.decode("utf-8", "replace")):
        out["hinweise"].append("paket.json enthält etwas, das wie ein Rechner-Pfad aussieht")
    out.update(modell=(b.get("modell") or {}).get("id"), version=b.get("version"))
    shas = {}
    for e in b.get("dateien", []):
        rel = e.get("pfad", "")
        n = pre + rel
        out["_beschrieben"].add(n)
        if n not in namen:
            out["fehler"].append(f"Fehlt: {rel}")
            continue
        daten = zf.read(n)
        if e.get("groesse") is not None and len(daten) != e["groesse"]:
            out["fehler"].append(f"Größe stimmt nicht: {rel}")
        sha = _sha_bytes(daten)
        shas[rel] = sha
        if e.get("sha256") != sha:
            out["fehler"].append(f"Prüfsumme stimmt nicht: {rel}")
    out["dateien"] = len(b.get("dateien", []))
    ton_datei = (b.get("ton") or {}).get("datei")             # AU1: Ton-Paket – Pflicht ist die Tondatei statt modell.glb
    for pflicht in (ton_datei or "modell.glb", "manifest.json"):
        if pflicht not in shas and not any(f"Fehlt: {pflicht}" == f for f in out["fehler"]):
            out["fehler"].append(f"Pflichtteil fehlt: {pflicht}")
    if "pruefsummen.sha256" in shas:                    # die Prüfsummenliste der Lieferung muss zum Inhalt passen
        for z in zf.read(pre + "pruefsummen.sha256").decode("utf-8", "replace").splitlines():
            sha, _, rel = z.strip().partition("  ")
            if rel and shas.get(rel) != sha:
                out["fehler"].append(f"pruefsummen.sha256 passt nicht zu {rel}")
    else:
        out["hinweise"].append("pruefsummen.sha256 fehlt")
    out["ok"] = not out["fehler"]
    return out
