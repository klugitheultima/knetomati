"""Aufträge: auftrag.json ist die Wahrheit, auftrag.md die lesbare Fassung."""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import date
from pathlib import Path

from core.dienste import _datei as d
from core.dienste import projekte

STATUS = ("eingang", "freigegeben", "in_arbeit", "abnahme", "bereitgestellt", "zurueck", "verworfen", "zusammengefuehrt",
          "vorab")
# VL1: „vorab“ = Timo hat eine Version vorab geliefert (das Spiel hat eine vorläufige Fassung), die Arbeit am Modell geht
# weiter. Setzt nur Timo in der App (lieferung.bereitstellen(vorab=True)), nie die KI über MCP. Feld „vorab_version“: die
# gelieferte Version; „vorab_wuensche“: Timo hat Wünsche geschickt – dann ist der Auftrag Arbeit für die KI (Regel 4:
# zurück → vorab mit Wünschen → freigegeben → Eingang). Jeder andere Status löscht „vorab_wuensche“.
# Offen = noch nicht abgeschlossen. Pro Modell soll höchstens EIN offener Auftrag führend sein (siehe ``fuehrender``).
# „zusammengefuehrt“: Der Auftrag lebt in einem neueren Auftrag desselben Modells weiter (Feld „zusammengefuehrt_in“);
# er zählt nicht mehr als offen und wartet auf niemanden.
OFFEN = ("eingang", "freigegeben", "in_arbeit", "zurueck", "abnahme", "vorab")
# Gleicher Status + gleicher Text so kurz hintereinander = Doppelklick bzw. zweites Abschicken: kein zweiter Verlaufseintrag
DOPPEL_SPERRE_S = 300
WEGE = ("ki", "skript", "hand", "fremd")
ARTEN = ("genau", "hoechstens", "mindestens", "bereich")
# Was bei „Nachbessern“ geändert werden soll (Feld "arten" im Auftrag, im Verlauf und je Markierung)
AENDERUNGEN = {
    "form": ("Form / 3D", "Geometrie, Maße, Proportionen – neu kneten."),
    "oberflaeche": ("Oberfläche & Farbe", "Materialien, Farbflecken, Schattierung – Geometrie NICHT neu kneten, "
                                          "nur den Materialschritt auf der vorhandenen Version wiederholen."),
    "teile": ("Teile", "Abtrennen, Baustein ersetzen, bewegliche Teile."),
    "detailgrad": ("Detailgrad", "Dreiecke, Löcher."),
}


def arten_normal(v) -> list[str]:
    """Bekannte Änderungsarten in fester Reihenfolge (None/alt → [])."""
    if not v:
        return []
    s = {str(x) for x in ([v] if isinstance(v, str) else v)}
    return [k for k in AENDERUNGEN if k in s]


def _arten_md(arten) -> list[str]:
    arten = arten_normal(arten)
    if not arten:
        return []
    z = ["", "## Was soll sich ändern", ""]
    z += [f"- {AENDERUNGEN[k][0]}: {AENDERUNGEN[k][1]}" for k in arten]
    if arten == ["oberflaeche"]:
        z += ["", "Nur Oberfläche: Geometrie nicht neu kneten."]
    return z
_ART_TEXT = {"genau": "", "hoechstens": "höchstens", "mindestens": "mindestens", "bereich": "Bereich"}


def _dir(projekt_id: str) -> Path:
    return projekte.projekt_pfad(projekt_id) / "auftraege"


def _finde(projekt_id: str, auftrag_id: str) -> Path:
    wurzel = _dir(projekt_id)
    if wurzel.is_dir():
        for p in sorted(wurzel.iterdir()):
            if p.is_dir() and p.name.split("_", 1)[-1] == auftrag_id and (p / "auftrag.json").is_file():
                return p
    raise FileNotFoundError(f"Auftrag nicht gefunden: {auftrag_id}")


def plaetze_normal(v) -> list[str]:
    """Materialplätze als saubere Liste: nimmt eine Liste oder Text „A, B und C“; ohne Doppelte, Reihenfolge bleibt."""
    if not v:
        return []
    teile = re.split(r"\s*,\s*|\s+und\s+|;", v) if isinstance(v, str) else [str(x) for x in v]
    out: list[str] = []
    for t in teile:
        t = t.strip()
        if t and t not in out:
            out.append(t)
    return out


def teile_normal(v) -> list[dict]:
    """Teile-Spec einer Baugruppe prüfen (core/dienste/baugruppen.py); leer -> []."""
    if not v:
        return []
    from core.dienste import baugruppen
    return baugruppen.normalisieren(v)


def _zahl(v) -> str:
    return f"{v:g}" if isinstance(v, (int, float)) else str(v)


def _md(a: dict) -> str:
    z = [f"# {a['titel']}", "",
         f"id: {a['id']}", f"projekt: {a.get('projekt', '')}", f"bereich: {a.get('bereich', '')}",
         f"modell: {a.get('modell', '')}", f"status: {a['status']}", f"weg: {a.get('weg', 'ki')}",
         f"absender: {a.get('absender', 'timo')}", f"erstellt: {a['erstellt']}",
         f"nacht: {'ja' if a.get('nacht') else 'nein'}",
         *([f"zusammengefuehrt_in: {a['zusammengefuehrt_in']}"] if a.get("zusammengefuehrt_in") else []),
         *([f"ziel: {a['ziel']}"] if a.get("ziel") else []), "",           # AU1: „ton“ = Ton-Objekt (modell „ton:<id>“)
         "## Was", "", a.get("beschreibung", ""), "", "## Maße", ""]
    for m in a.get("masse", []):
        w = _zahl(m["wert"]) + (f"–{_zahl(m['wert2'])}" if m.get("wert2") is not None else "")
        art = m.get("art", "genau")
        z.append(f"- {m['was']}: {w} {m.get('einheit', 'm')}" + (f" ({art})" if art != "genau" else ""))
    z += _arten_md(a.get("arten"))
    z += ["", "## Vorgaben", ""]
    if a.get("max_dreiecke"):
        z.append(f"- max_dreiecke: {a['max_dreiecke']}")
    if a.get("mass_toleranz") is not None:
        z.append(f"- mass_toleranz: {a['mass_toleranz']}")
    if a.get("materialplaetze"):
        z.append("- materialplaetze: " + ", ".join(a["materialplaetze"]))
    if a.get("teile"):
        z += ["", "## Teile", "", "Baugruppe: " + ", ".join(f"{t['name']} ({t['art']})" for t in a["teile"]), "",
              "```json", json.dumps(a["teile"], ensure_ascii=False, indent=2), "```"]
    z += ["", "## Lieferung", ""]
    z.append("- anhaenge: " + ", ".join(a.get("anhaenge", [])) if a.get("anhaenge") else "")
    if a.get("notiz"):
        z += ["", "## Notiz", "", a["notiz"]]
    return "\n".join(z).rstrip() + "\n"


def toleranz_normal(v):
    """``mass_toleranz`` wie angegeben speichern: Zahl (0.05 = Anteil, 5 = Prozent) oder Text wie „5 %“; leer → None.
    Ausgewertet wird sie in versionen._toleranz."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    t = str(v).strip()
    if not t:
        return None
    try:
        z = float(t.replace(",", "."))
        return int(z) if z.is_integer() else z
    except ValueError:
        return t


def _speichern(p: Path, a: dict) -> dict:
    d.json_schreiben(p / "auftrag.json", a)
    d.schreiben(p / "auftrag.md", _md(a))
    return a


# Lese-Speicher für ``liste``: je Projektordner {Ordnername: (Stand, Text, Dict)}. Stand = (mtime_ns, Größe, inode) von
# auftrag.json – _speichern schreibt atomar (neue inode), Änderungen von außen fallen über mtime/Größe auf. Je Aufruf
# kostet das nur ein scandir + ein stat je Auftrag statt Lesen + JSON-Parsen (Entscheiden fragt je Karte mehrfach).
# Die gespeicherten Dicts verlassen das Modul nie: Aufrufer bekommen frische Kopien (json.loads aus dem Text).
_SPEICHER: dict[str, dict[str, tuple]] = {}
_SPEICHER_SPERRE = threading.Lock()


def _alle(projekt_id: str) -> list[tuple[str, str, dict]]:
    """Alle Aufträge des Projekts als (Ordnername, JSON-Text, geteiltes Dict), nach Ordnername sortiert. Das Dict
    NICHT verändern und nicht herausgeben (Kopie: ``json.loads(text)``)."""
    wurzel = _dir(projekt_id)
    try:
        eintraege = sorted((e.name, e.path) for e in os.scandir(wurzel))
    except (FileNotFoundError, NotADirectoryError):
        return []
    with _SPEICHER_SPERRE:
        alt = _SPEICHER.get(str(wurzel), {})
    neu: dict[str, tuple] = {}
    out = []
    for name, pfad in eintraege:
        datei = os.path.join(pfad, "auftrag.json")
        try:
            st = os.stat(datei)
        except (FileNotFoundError, NotADirectoryError):
            continue
        stand = (st.st_mtime_ns, st.st_size, st.st_ino)
        e = alt.get(name)
        if e is None or e[0] != stand:
            try:
                text = Path(datei).read_text(encoding="utf-8")
            except FileNotFoundError:
                continue
            e = (stand, text, json.loads(text))
        neu[name] = e
        out.append((name, e[1], e[2]))
    with _SPEICHER_SPERRE:
        _SPEICHER[str(wurzel)] = neu
    return out


def liste(projekt_id: str, status=None) -> list[dict]:
    """Alle Aufträge (optional nur mit ``status``), nach Ordnername sortiert. Gibt eigene Kopien zurück."""
    return [json.loads(text) for _n, text, a in _alle(projekt_id) if status is None or a.get("status") == status]


def anlegen(projekt_id: str, daten: dict) -> dict:
    projekte.projekt_pfad(projekt_id)
    titel = daten.get("titel") or daten.get("id") or "Auftrag"
    wurzel = _dir(projekt_id)
    vorhanden = {p.name.split("_", 1)[-1] for p in wurzel.iterdir()} if wurzel.is_dir() else set()
    aid = d.eindeutig(d.slug(daten.get("id") or titel), lambda k: k in vorhanden)
    weg = daten.get("weg", "ki")
    if weg not in WEGE:
        raise ValueError(f"Unbekannter Weg: {weg}")
    masse = []
    for m in daten.get("masse", []) or []:
        art = m.get("art", "genau")
        if art not in ARTEN:
            raise ValueError(f"Unbekannte Maßart: {art}")
        e = {"was": m["was"], "wert": m["wert"], "wert2": m.get("wert2"), "einheit": m.get("einheit", "m"), "art": art}
        if toleranz_normal(m.get("toleranz")) is not None:          # Toleranz nur für dieses Maß
            e["toleranz"] = toleranz_normal(m.get("toleranz"))
        masse.append(e)
    a = {"id": aid, "titel": titel, "projekt": projekt_id, "bereich": daten.get("bereich", ""),
         "modell": daten.get("modell") or d.slug(titel), "status": "eingang", "weg": weg,
         "absender": daten.get("absender", "timo"), "erstellt": d.jetzt(),
         "nacht": bool(daten.get("nacht", False)), "masse": masse,
         "max_dreiecke": daten.get("max_dreiecke"), "materialplaetze": plaetze_normal(daten.get("materialplaetze")),
         "teile": teile_normal(daten.get("teile")),
         "beschreibung": daten.get("beschreibung", ""),
         "anhaenge": list(daten.get("anhaenge", []))}
    if arten_normal(daten.get("arten")):
        a["arten"] = arten_normal(daten.get("arten"))
    tol = toleranz_normal(daten.get("mass_toleranz", daten.get("toleranz")))
    if tol is not None:                                # Maßtoleranz für alle Maße (sonst ±10 %, versionen._toleranz)
        a["mass_toleranz"] = tol
    if daten.get("teile_fehler"):
        a["notiz"] = daten["teile_fehler"]
    if daten.get("ziel") == "ton" or str(a["modell"]).startswith("ton:"):   # AU1: Ziel ist ein Ton-Objekt (core/dienste/ton.py)
        a["ziel"] = "ton"
    p = wurzel / f"{date.today().isoformat()}_{aid}"
    (p / "anhaenge").mkdir(parents=True, exist_ok=True)
    _speichern(p, a)
    _chat("bei_anlegen", projekt_id, a)
    return a


def lade(projekt_id: str, auftrag_id: str) -> dict:
    """Ein Auftrag (eigene Kopie, aus dem Lese-Speicher von ``liste``). FileNotFoundError, wenn es ihn nicht gibt."""
    for name, text, _a in _alle(projekt_id):                 # gleiche Regel wie _finde: Ordner „<datum>_<id>“
        if name.split("_", 1)[-1] == auftrag_id:
            return json.loads(text)
    raise FileNotFoundError(f"Auftrag nicht gefunden: {auftrag_id}")


def markdown(projekt_id: str, auftrag_id: str) -> str:
    return (_finde(projekt_id, auftrag_id) / "auftrag.md").read_text(encoding="utf-8")


def aendern(projekt_id: str, auftrag_id: str, **felder) -> dict:
    p = _finde(projekt_id, auftrag_id)
    a = d.json_lesen(p / "auftrag.json")
    a.update(felder)
    return _speichern(p, a)


def status_setzen(projekt_id: str, auftrag_id: str, status: str, notiz: str = "", arten=None,
                  vorab_wuensche: bool | None = None, vorab_version: int | None = None) -> dict:
    """``arten``: was sich ändern soll (siehe AENDERUNGEN); steht dann im Verlaufseintrag und als aktueller Stand im Auftrag.
    VL1: ``vorab_wuensche``/``vorab_version`` nur beim Status „vorab“ (siehe STATUS); jeder andere Status löscht
    „vorab_wuensche“."""
    if status not in STATUS:
        raise ValueError(f"Unbekannter Status: {status}")
    p = _finde(projekt_id, auftrag_id)
    a = d.json_lesen(p / "auftrag.json")
    if _doppelt(a, status, notiz, arten) and not (status == "vorab" and vorab_wuensche and not a.get("vorab_wuensche")):
        return a
    if status == "vorab":
        if vorab_version is not None:
            a["vorab_version"] = int(vorab_version)
        if vorab_wuensche is not None:
            if vorab_wuensche:
                a["vorab_wuensche"] = True
            else:
                a.pop("vorab_wuensche", None)
    else:
        a.pop("vorab_wuensche", None)
    a["status"] = status
    eintrag = {"zeit": d.jetzt(), "status": status, "notiz": notiz}
    if status in ABGESCHLOSSEN and a.pop("geparkt", None) is not None:
        eintrag["ausgeparkt"] = True                   # PK1: abgeschlossen = nicht mehr geparkt
    if arten is not None:
        eintrag["arten"] = arten_normal(arten)
        if eintrag["arten"]:
            a["arten"] = eintrag["arten"]
        else:
            a.pop("arten", None)
    a.setdefault("verlauf", []).append(eintrag)
    if notiz:
        a["notiz"] = notiz
    _speichern(p, a)
    if status == "abnahme":
        _zurueckgegebene_version_wieder_vorlegen(projekt_id, a, notiz)
    _chat("bei_status", projekt_id, a, eintrag)
    return a


# ---- PK1: Parken – Timo legt einen Auftrag (und damit sein Modell) zur Seite ---------------------------------------
# Feld „geparkt“ = {zeit, grund, vorher_status}. Der Status bleibt (z. B. „vorab“), geparkt ist ein Zusatz: Geparktes wartet
# weder auf Timo noch auf die KI, kommt in keine Warteschlange, Runde oder Arbeitsliste, bis Timo es zurückholt. Parken und
# Ausparken nur in der App (Timo) bzw. vom Planer per Python – nie über MCP. Abschließen (bereitgestellt, verworfen,
# zusammengeführt) parkt von selbst aus.
ABGESCHLOSSEN = ("bereitgestellt", "verworfen", "zusammengefuehrt")
GEPARKT_HINWEIS = "geparkt – nicht bearbeiten (nur Timo holt es zurück)"


def ist_geparkt(a: dict | None) -> bool:
    return bool(a) and isinstance(a.get("geparkt"), dict)


def parken(projekt_id: str, auftrag_id: str, grund: str = "") -> dict:
    """Auftrag parken (nur offene Aufträge). Schon geparkt: nichts ändern. Verlaufseintrag + Chat „🅿️ Geparkt – …“."""
    p = _finde(projekt_id, auftrag_id)
    a = d.json_lesen(p / "auftrag.json")
    if ist_geparkt(a):
        return a
    if a.get("status") not in OFFEN:
        raise ValueError(f"Nur offene Aufträge lassen sich parken (Status: {a.get('status')})")
    grund = " ".join(str(grund or "").split())
    a["geparkt"] = {"zeit": d.jetzt(), "grund": grund, "vorher_status": a.get("status")}
    a.pop("bearbeitung", None)             # wer gerade daran baut, ist ab jetzt ausgetragen
    a.setdefault("verlauf", []).append({"zeit": a["geparkt"]["zeit"], "status": a.get("status", ""),
                                        "notiz": "Geparkt" + (f" – {grund}" if grund else ""), "hinweis": True,
                                        "parken": "geparkt"})
    _speichern(p, a)
    _chat("bei_hinweis", projekt_id, a)
    return a


def ausparken(projekt_id: str, auftrag_id: str) -> dict:
    """Geparkten Auftrag wieder aufnehmen (Status bleibt, wie er war). Nicht geparkt: nichts ändern."""
    p = _finde(projekt_id, auftrag_id)
    a = d.json_lesen(p / "auftrag.json")
    if not ist_geparkt(a):
        return a
    a.pop("geparkt", None)
    a.setdefault("verlauf", []).append({"zeit": d.jetzt(), "status": a.get("status", ""), "notiz": "Wieder aufgenommen",
                                        "hinweis": True, "parken": "ausgeparkt"})
    _speichern(p, a)
    _chat("bei_hinweis", projekt_id, a)
    return a


def geparkte(projekt_id: str) -> list[dict]:
    """Alle geparkten Aufträge des Projekts (Kopien)."""
    return [json.loads(text) for _n, text, a in _alle(projekt_id) if isinstance(a.get("geparkt"), dict)]


def geparkte_modelle(projekt_id: str) -> dict[tuple[str, str], dict]:
    """{(bereich, modell): Auftrag} der geparkten Modelle: Modelle, deren führender Auftrag geparkt ist. Aufträge ohne
    Bereich stehen unter („“, modell) – ``modell_geparkt`` prüft beides."""
    out = {}
    for a in geparkte(projekt_id):
        if not a.get("modell"):
            continue
        f = fuehrender(projekt_id, a.get("bereich") or None, a["modell"])
        if f is not None and f.get("id") == a.get("id"):
            out[(a.get("bereich") or "", a["modell"])] = a
    return out


def modell_geparkt(projekt_id: str, bereich_id: str | None, modell_id: str, geparkt: dict | None = None) -> dict | None:
    """Der geparkte (führende) Auftrag des Modells, sonst None. ``geparkt``: schon gelesenes ``geparkte_modelle``."""
    if not projekt_id or not modell_id:
        return None
    try:
        g = geparkte_modelle(projekt_id) if geparkt is None else geparkt
    except OSError:
        return None
    if bereich_id is None:
        return next((a for (_b, m), a in g.items() if m == modell_id), None)
    return g.get((bereich_id or "", modell_id)) or g.get(("", modell_id))


def _zurueckgegebene_version_wieder_vorlegen(projekt_id: str, a: dict, notiz: str) -> None:
    """Auftrag geht auf „abnahme“, aber die neueste Version des Modells steht noch auf „zurueck“: Die KI legt sie
    unverändert erneut vor (z. B. nach einer Klärung mit der Spiel-Session). Dann muss auch die Version wieder auf
    „abnahme“, sonst zählt „Wartet auf dich“ den Auftrag, „Entscheiden“ zeigt die Version aber nicht (27.12.)."""
    try:
        from core.dienste import projekte, versionen
        b, m = a.get("bereich"), a.get("modell")
        if not b or not m:
            return
        ordner = projekte.modell_pfad(projekt_id, b, m) / "versionen"
        nummern = sorted(int(x.name[1:]) for x in ordner.glob("v*") if x.name[1:].isdigit() and (x / "manifest.json").is_file())
        if not nummern:
            return
        vd = ordner / f"v{nummern[-1]}"
        if versionen.manifest_lesen(vd).get("status") != "zurueck":
            return
        versionen.manifest_aendern(vd, status="abnahme", erneut_vorgelegt={"zeit": d.jetzt(), "notiz": notiz})
        projekte.modell_speichern(projekt_id, b, m, {"status": "abnahme"})
    except Exception:  # noqa: BLE001 – der Auftragsstatus selbst ist schon gespeichert
        pass


def _chat(fn: str, *args, **kw) -> None:
    """Statuswechsel/neuer Auftrag auch in den Werkstatt-Chat (core/dienste/chat.py). Fehler dort stören nie den Auftrag."""
    try:
        from core.dienste import chat
        getattr(chat, fn)(*args, **kw)
    except Exception:  # noqa: BLE001
        pass


def _teile_text(t: str) -> list[str]:
    """Text in „; “-Abschnitte zerlegen, Wiederholungen weg (aus „X; X“ wird [X])."""
    out: list[str] = []
    for x in (t or "").split(";"):
        x = " ".join(x.split())
        if x and x not in out:
            out.append(x)
    return out


def _sekunden_her(iso: str) -> float | None:
    from datetime import datetime
    try:
        t = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    return (datetime.now(t.tzinfo) - t).total_seconds() if t.tzinfo else (datetime.now() - t).total_seconds()


def _doppelt(a: dict, status: str, notiz: str, arten=None) -> bool:
    """Ist das derselbe Eintrag wie der letzte im Verlauf (gleicher Status, gleicher Text – auch als „X; X“ –,
    gleiche Arten) innerhalb von DOPPEL_SPERRE_S? Dann wäre ein neuer Eintrag ein Doppel."""
    v = a.get("verlauf") or []
    if not v or a.get("status") != status:
        return False
    e = v[-1]
    if e.get("status") != status or e.get("hinweis") or _teile_text(e.get("notiz", "")) != _teile_text(notiz):
        return False
    if arten is not None and arten_normal(e.get("arten")) != arten_normal(arten):
        return False
    her = _sekunden_her(e.get("zeit", ""))
    return her is not None and -5 <= her <= DOPPEL_SPERRE_S


def hinweis_anhaengen(projekt_id: str, auftrag_id: str, notiz: str) -> dict:
    """Verlaufseintrag OHNE Statuswechsel (``hinweis: true``, Status = aktueller Status). Das Feld „notiz“ des Auftrags
    (z. B. Timos Wünsche) bleibt unverändert. Gleicher Hinweis kurz hintereinander wird nicht doppelt eingetragen."""
    p = _finde(projekt_id, auftrag_id)
    a = d.json_lesen(p / "auftrag.json")
    v = a.setdefault("verlauf", [])
    if v and v[-1].get("hinweis") and v[-1].get("notiz") == notiz:
        her = _sekunden_her(v[-1].get("zeit", ""))
        if her is not None and her <= DOPPEL_SPERRE_S:
            return a
    v.append({"zeit": d.jetzt(), "status": a.get("status", ""), "notiz": notiz, "hinweis": True})
    a = _speichern(p, a)
    _chat("bei_hinweis", projekt_id, a)
    return a


# ---- Einlesen fremd abgelegter .md ------------------------------------------------------

_KOPF = re.compile(r"^([A-Za-zÄÖÜäöüß_]+)\s*:\s*(.*)$")
_MASS = re.compile(r"^-?\s*([a-zäöüß]+)\s*:\s*([\d.,]+)(?:\s*[–-]\s*([\d.,]+))?\s*(mm|cm|m)?\s*(?:\((\w+)\))?\s*$",
                   re.I)


def _f(s: str) -> float:
    return float(s.replace(",", "."))


def _parse_md(text: str, fallback_titel: str) -> dict:
    kopf: dict = {}
    abschnitte: dict[str, list[str]] = {}
    titel = None
    akt = None
    for zeile in text.splitlines():
        if zeile.startswith("## "):
            akt = zeile[3:].strip().lower().replace("ß", "ss")
            abschnitte[akt] = []
        elif zeile.startswith("# ") and titel is None and akt is None:
            titel = zeile[2:].strip()
        elif akt is None:
            m = _KOPF.match(zeile.strip())
            if m:
                kopf[m.group(1).lower()] = m.group(2).strip()
        else:
            abschnitte[akt].append(zeile)
    daten = {"titel": kopf.get("titel") or titel or fallback_titel}
    for k in ("id", "bereich", "modell", "weg", "absender"):
        if kopf.get(k):
            daten[k] = kopf[k]
    daten["nacht"] = kopf.get("nacht", "").lower() in ("ja", "true", "1")
    if kopf.get("max_dreiecke", "").isdigit():
        daten["max_dreiecke"] = int(kopf["max_dreiecke"])
    if toleranz_normal(kopf.get("mass_toleranz")) is not None:
        daten["mass_toleranz"] = toleranz_normal(kopf["mass_toleranz"])
    daten["beschreibung"] = "\n".join(abschnitte.get("was", [])).strip()
    masse = []
    for zeile in abschnitte.get("masse", []):
        m = _MASS.match(zeile.strip())
        if m:
            art = (m.group(5) or "genau").lower()
            art = {"höchstens": "hoechstens"}.get(art, art)
            masse.append({"was": m.group(1).lower().replace("ö", "oe").replace("ü", "ue").replace("ä", "ae"),
                          "wert": _f(m.group(2)), "wert2": _f(m.group(3)) if m.group(3) else None,
                          "einheit": (m.group(4) or "m").lower(), "art": art if art in ARTEN else "genau"})
    daten["masse"] = masse
    teile_text = "\n".join(abschnitte.get("teile", []))
    m = re.search(r"```(?:json)?\s*\n(.*?)\n```", teile_text, re.S)
    if m:
        try:
            daten["teile"] = teile_normal(json.loads(m.group(1)))
        except (json.JSONDecodeError, ValueError) as e:
            daten["teile_fehler"] = f"Teile nicht lesbar: {e}"
    for zeile in abschnitte.get("vorgaben", []):
        m = re.match(r"-?\s*max_dreiecke\s*:\s*(\d+)", zeile.strip())
        if m:
            daten["max_dreiecke"] = int(m.group(1))
        m = re.match(r"-?\s*mass_?toleranz\s*:\s*(.+)", zeile.strip(), re.I)
        if m and toleranz_normal(m.group(1)) is not None:
            daten["mass_toleranz"] = toleranz_normal(m.group(1))
        m = re.match(r"-?\s*materialpl(?:ä|ae|a)tze\s*:\s*(.+)", zeile.strip(), re.I)
        if m:
            daten["materialplaetze"] = plaetze_normal(m.group(1))
    return daten


def einlesen(projekt_id: str) -> int:
    """Übernimmt .md-Aufträge ohne JSON (lose Dateien oder Ordner ohne auftrag.json)."""
    wurzel = _dir(projekt_id)
    if not wurzel.is_dir():
        return 0
    n = 0
    for p in sorted(wurzel.iterdir()):
        if p.is_file() and p.suffix == ".md":
            text = p.read_text(encoding="utf-8", errors="replace")
            daten = _parse_md(text, p.stem)
            a = anlegen(projekt_id, daten)
            neu = _finde(projekt_id, a["id"])
            d.schreiben(neu / "auftrag_original.md", text)
            p.unlink()
            n += 1
        elif p.is_dir() and (p / "auftrag.md").is_file() and not (p / "auftrag.json").is_file():
            text = (p / "auftrag.md").read_text(encoding="utf-8", errors="replace")
            daten = _parse_md(text, p.name.split("_", 1)[-1])
            vorhanden = {q.name.split("_", 1)[-1] for q in wurzel.iterdir() if (q / "auftrag.json").is_file()}
            aid = d.eindeutig(d.slug(daten.get("id") or daten["titel"]), lambda k: k in vorhanden)
            weg = daten.get("weg", "ki") if daten.get("weg") in WEGE else "ki"
            a = {"id": aid, "titel": daten["titel"], "projekt": projekt_id, "bereich": daten.get("bereich", ""),
                 "modell": daten.get("modell") or d.slug(daten["titel"]), "status": "eingang", "weg": weg,
                 "absender": daten.get("absender", "fremd"), "erstellt": d.jetzt(),
                 "nacht": daten["nacht"], "masse": daten["masse"], "max_dreiecke": daten.get("max_dreiecke"),
                 "materialplaetze": daten.get("materialplaetze", []), "teile": daten.get("teile", []),
                 "beschreibung": daten["beschreibung"],
                 "anhaenge": sorted(x.name for x in (p / "anhaenge").iterdir()) if (p / "anhaenge").is_dir() else []}
            if daten.get("teile_fehler"):
                a["notiz"] = daten["teile_fehler"]
            d.schreiben(p / "auftrag_original.md", text)
            _speichern(p, a)
            n += 1
    return n


# ---- Anhänge und Zuordnung Auftrag <-> Modell (nur lesen) ---------------------------------

ANHANG_BILD = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
ANHANG_3D = {".glb", ".gltf"}
ANHANG_TEXT = {".md", ".txt", ".json", ".toml", ".csv"}


def ordner(projekt_id: str, auftrag_id: str) -> Path:
    """Ordner des Auftrags (mit auftrag.json, auftrag.md und anhaenge/)."""
    return _finde(projekt_id, auftrag_id)


def anhang_art(pfad) -> str:
    """„bild“, „3d“, „text“ oder „sonst“ – entscheidet, wie ein Anhang angezeigt wird."""
    e = Path(pfad).suffix.lower()
    return "bild" if e in ANHANG_BILD else "3d" if e in ANHANG_3D else "text" if e in ANHANG_TEXT else "sonst"


def anhaenge(projekt_id: str, auftrag_id: str) -> list[dict]:
    """Alle Dateien in anhaenge/ des Auftrags: [{datei, pfad, art, bytes}].

    Reihenfolge wie im Feld „anhaenge“ des Auftrags, danach weitere Dateien im Ordner (alphabetisch).
    Liest nur – an den Anhängen wird nie etwas geändert."""
    p = _finde(projekt_id, auftrag_id)
    ad = p / "anhaenge"
    if not ad.is_dir():
        return []
    a = d.json_lesen(p / "auftrag.json", {})
    da = {f.name: f for f in ad.iterdir() if f.is_file() and not f.name.startswith(".")}
    reihe = [n for n in (a.get("anhaenge") or []) if n in da]
    reihe += sorted(n for n in da if n not in reihe)
    out = []
    for n in reihe:
        f = da[n]
        try:
            groesse = f.stat().st_size
        except OSError:
            groesse = 0
        out.append({"datei": n, "pfad": str(f), "art": anhang_art(f), "bytes": groesse})
    return out


def zum_modell(projekt_id: str, bereich_id: str, modell_id: str) -> dict | None:
    """Der Auftrag, der zu einem Modell gehört (= ``fuehrender``): der neueste offene, sonst der neueste
    bereitgestellte. Verworfene und zusammengeführte zählen nicht. Sonst None."""
    return fuehrender(projekt_id, bereich_id, modell_id)


# ---- Ein führender Auftrag pro Modell ---------------------------------------------------------------

def _alter(a: dict):
    """Sortierschlüssel „älter zuerst“: Erstellzeit, dann Ordner-/ID-Reihenfolge."""
    from datetime import datetime
    try:
        t = datetime.fromisoformat(a.get("erstellt") or "")
        z = t.timestamp() if t.tzinfo else t.astimezone().timestamp()
    except ValueError:
        z = 0.0
    return (z, a.get("id", ""))


def des_modells(projekt_id: str, bereich_id: str | None, modell_id: str) -> list[dict]:
    """Alle Aufträge eines Modells, älteste zuerst. Aufträge ohne Bereich zählen zu jedem Bereich."""
    out = [json.loads(text) for _n, text, a in _alle(projekt_id) if a.get("modell") == modell_id
           and (bereich_id is None or a.get("bereich", "") in (bereich_id, ""))]
    out.sort(key=_alter)
    return out


def verfolgen(projekt_id: str, auftrag_id: str | None) -> dict | None:
    """Lädt den Auftrag und folgt „zusammengefuehrt_in“ bis zum Auftrag, in dem er weiterlebt (None, wenn es ihn nicht gibt)."""
    gesehen: set = set()
    a = None
    while auftrag_id and auftrag_id not in gesehen:
        gesehen.add(auftrag_id)
        try:
            a = lade(projekt_id, auftrag_id)
        except FileNotFoundError:
            return a
        if a.get("status") != "zusammengefuehrt":
            return a
        auftrag_id = a.get("zusammengefuehrt_in")
    return a


def auftrag_der_version(projekt_id: str, modell_id: str, n: int | None, manifest: dict | None = None) -> str | None:
    """Welcher Auftrag hat Version ``n`` gebaut? Manifest-Feld „auftrag“, Eingabe „auftrag:<id>/…“ oder ein
    Verlaufseintrag „Lieferung <modell>_v<n>“ bzw. „v<n> zur Abnahme bereit“. Sonst None."""
    man = manifest or {}
    if man.get("auftrag"):
        return str(man["auftrag"])
    for e in man.get("eingaben") or []:
        if isinstance(e, str) and e.startswith("auftrag:"):
            return e[len("auftrag:"):].split("/", 1)[0] or None
    if n is None:
        return None
    muster = re.compile(rf"(Lieferung {re.escape(modell_id)}_v{int(n)}\b|\bv{int(n)}\b.*zur Abnahme bereit)")
    for a in reversed(des_modells(projekt_id, None, modell_id)):
        if any(muster.search(e.get("notiz") or "") for e in a.get("verlauf") or []):
            return a["id"]
    return None


def fuehrender(projekt_id: str, bereich_id: str | None, modell_id: str, auftrag_id: str | None = None) -> dict | None:
    """DER Auftrag eines Modells: der neueste offene (Status in OFFEN). Gibt es keinen offenen, der Auftrag
    ``auftrag_id`` (z. B. der, der die Version gebaut hat – zusammengeführte werden verfolgt), sonst der neueste
    nicht verworfene/zusammengeführte. None, wenn es keinen gibt."""
    alle = des_modells(projekt_id, bereich_id, modell_id)
    offen = [a for a in alle if a.get("status") in OFFEN]
    if offen:
        return offen[-1]
    if auftrag_id:
        a = verfolgen(projekt_id, auftrag_id)
        if a and a.get("status") not in ("verworfen", "zusammengefuehrt"):
            return a
    rest = [a for a in alle if a.get("status") not in ("verworfen", "zusammengefuehrt")]
    return rest[-1] if rest else None


def zusammenfuehren(projekt_id: str, alt_id: str, neu_id: str, notiz: str, hinweis_neu: str | None = None) -> dict:
    """Auftrag ``alt_id`` lebt in ``neu_id`` weiter: Status „zusammengefuehrt“, Feld „zusammengefuehrt_in“, Verlaufsnotiz.
    Der neue Auftrag bekommt einen Hinweis im Verlauf (Status bleibt). Gibt den alten Auftrag zurück."""
    if alt_id == neu_id:
        raise ValueError("Ein Auftrag kann nicht mit sich selbst zusammengeführt werden")
    lade(projekt_id, neu_id)                    # gibt es das Ziel? sonst FileNotFoundError, bevor etwas geändert ist
    a = status_setzen(projekt_id, alt_id, "zusammengefuehrt", notiz)
    a = aendern(projekt_id, alt_id, zusammengefuehrt_in=neu_id)
    hinweis_anhaengen(projekt_id, neu_id, hinweis_neu or f"Auftrag „{a.get('titel', alt_id)}“ ({alt_id}) ist hier zusammengeführt.")
    return a


def abnahmen_zusammenfuehren(projekt_id: str, bereich_id: str | None, modell_id: str, fuehrend_id: str, anlass: str) -> list[str]:
    """Alle ANDEREN Aufträge des Modells, die noch auf „abnahme“ stehen, in ``fuehrend_id`` zusammenführen – sonst meldet
    einer „wartet auf dich“, obwohl die Arbeit im führenden Auftrag weitergeht. Gibt ihre IDs zurück."""
    try:
        ziel = lade(projekt_id, fuehrend_id)
    except FileNotFoundError:
        return []
    out = []
    for a in des_modells(projekt_id, bereich_id, modell_id):
        if a["id"] != fuehrend_id and a.get("status") == "abnahme":
            zusammenfuehren(projekt_id, a["id"], fuehrend_id, f"{anlass} – weiter in Auftrag {ziel.get('titel', fuehrend_id)}")
            out.append(a["id"])
    return out


# ---- Wer arbeitet gerade daran? (KI-Sitzungen, die per Skript bauen) ---------------------------------------

# PG1: Fortschritt der KI-Arbeit. Ohne neue Meldung so lange gilt die Meldung als still („keine Meldung seit 20 min“).
STILL_MIN = 20
VERLAUF_MAX = 12          # so viele Schritte merkt sich „bearbeitung.schritte“


def _ganz(v, name: str, minimum: int = 0):
    if v is None or v == "":
        return None
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        raise ValueError(f"„{name}“ ist keine Zahl: {v}") from None
    if n < minimum:
        raise ValueError(f"„{name}“ muss mindestens {minimum} sein")
    return n


def bearbeitung_gilt(b: dict | None, jetzt_=None) -> bool:
    """Gilt die Meldung „bearbeitung“ noch? Wie eine Wach-Sperre – die 12 h ohne „bis“ zählen ab der letzten Meldung."""
    from core.dienste import nachtbetrieb as nb
    if not isinstance(b, dict) or not b.get("wer"):
        return False
    return nb.sperre_pruefen({**b, "seit": b.get("gemeldet") or b.get("seit")}, jetzt_)[0]


def bearbeitung_setzen(projekt_id: str, auftrag_id: str, wer: str, bis=None, schritt=None, nr=None, von=None,
                       prozent=None) -> dict:
    """Optionales Feld „bearbeitung“ = {wer, seit, bis, gemeldet, schritt, nr, von, prozent, schritte}: eine KI-Sitzung meldet
    „ich baue gerade an diesem Auftrag“ – und mit ``schritt``/``nr``/``von``/``prozent`` wie weit sie ist.

    ``bis``: ISO-Zeit, Minuten (Zahl) oder None (dann gilt es höchstens 12 h ab „seit“, wie bei Wach-Sperren).
    Meldet dieselbe Sitzung erneut (Fortschritt), bleibt „seit“ – der Chat bekommt dann keine zweite Nachricht. Nicht
    gemeldete Fortschrittsfelder bleiben vom letzten Aufruf stehen, solange der Schritt nicht wechselt.
    Ändert den Status nicht – das bleibt Timos bzw. des Programms Sache."""
    from datetime import timedelta
    from core.dienste import nachtbetrieb as nb
    if not str(wer or "").strip():
        raise ValueError("„wer“ fehlt")
    wer = str(wer).strip()
    nr, von = _ganz(nr, "nr", 1), _ganz(von, "von", 1)
    if prozent not in (None, ""):
        try:
            prozent = max(0.0, min(100.0, float(prozent)))
        except (TypeError, ValueError):
            raise ValueError(f"„prozent“ ist keine Zahl: {prozent}") from None
    else:
        prozent = None
    if nr is not None and von is not None and nr > von:
        von = nr
    schritt = " ".join(str(schritt).split()) if schritt not in (None, "") else None
    t = nb.jetzt()
    if isinstance(bis, (int, float)) and not isinstance(bis, bool):
        bis_t = t + timedelta(minutes=float(bis))
    elif bis:
        bis_t = nb._zeit(bis)
        if bis_t is None:
            raise ValueError(f"„bis“ ist keine ISO-Zeit: {bis}")
    else:
        bis_t = None
    alt = lade(projekt_id, auftrag_id).get("bearbeitung")
    weiter = isinstance(alt, dict) and alt.get("wer") == wer and bearbeitung_gilt(alt, t)
    b = {"wer": wer, "seit": alt.get("seit") if weiter and alt.get("seit") else nb._iso(t),
         "bis": nb._iso(bis_t) if bis_t else (alt.get("bis") if weiter and not bis else None),
         "gemeldet": nb._iso(t)}
    vorher = alt if weiter else {}
    neuer_schritt = schritt is not None and (schritt != vorher.get("schritt") or (nr is not None and nr != vorher.get("nr")))
    for k_, v in (("schritt", schritt), ("nr", nr), ("von", von), ("prozent", prozent)):
        if v is not None:
            b[k_] = v
        elif vorher.get(k_) is not None and not (neuer_schritt and k_ in ("prozent",)):
            b[k_] = vorher[k_]                    # „von“ und „nr“ gelten weiter; Prozent nur im selben Schritt
    verlauf = list(vorher.get("schritte") or [])
    if schritt is not None or nr is not None or prozent is not None:
        eintrag = {"zeit": nb._iso(t), **{k_: b[k_] for k_ in ("schritt", "nr", "von", "prozent") if b.get(k_) is not None}}
        if verlauf and all(verlauf[-1].get(k_) == eintrag.get(k_) for k_ in ("schritt", "nr")):
            verlauf[-1] = eintrag                 # derselbe Schritt: nur den Stand nachziehen
        else:
            verlauf.append(eintrag)
    if verlauf:
        b["schritte"] = verlauf[-VERLAUF_MAX:]
    a = aendern(projekt_id, auftrag_id, bearbeitung=b)
    _chat("bei_bearbeitung", projekt_id, a)        # Schlüssel „seit“: Fortschritt derselben Sitzung = keine neue Nachricht
    return a


def bearbeitung_beenden(projekt_id: str, auftrag_id: str) -> dict:
    p = _finde(projekt_id, auftrag_id)
    a = d.json_lesen(p / "auftrag.json")
    hatte = bool(a.pop("bearbeitung", None))
    _speichern(p, a)
    if hatte:
        _chat("bei_bearbeitung", projekt_id, a, fertig=True)
    return a


_FERTIG = ("abnahme", "bereitgestellt", "verworfen", "zusammengefuehrt")


def ki_bearbeitung(auftrag: dict | None, sperren: list[dict] | None = None) -> dict:
    """Arbeitet gerade eine KI-Sitzung an diesem Auftrag? Nur lesen, ohne Qt.

    Rückgabe {"stufe": "auftrag" | "allgemein" | "", "wer": [...], "seit": ISO | None}:
    * „auftrag“: genau dieser Auftrag wird gebaut – gültiges Feld „bearbeitung“, oder Status „in_arbeit“ beim Weg „skript“.
    * „allgemein“: irgendeine KI-Sitzung hält gerade eine Wach-Sperre (werkstatt/wach/), ohne Zuordnung zum Auftrag.
    * „“: nichts bekannt (oder der Auftrag ist schon fertig)."""
    from core.dienste import nachtbetrieb as nb
    leer = {"stufe": "", "wer": [], "seit": None}
    if not auftrag or auftrag.get("status") in _FERTIG:
        return leer
    if sperren is None:
        try:
            sperren = nb.gueltige_sperren()
        except OSError:
            sperren = []
    wer_sperren = [str(s.get("wer")) for s in sperren if s.get("wer")]
    b = auftrag.get("bearbeitung")
    if bearbeitung_gilt(b):
        return {"stufe": "auftrag", "wer": [str(b["wer"])], "seit": b.get("seit")}
    if auftrag.get("status") == "in_arbeit" and auftrag.get("weg") == "skript":
        return {"stufe": "auftrag", "wer": wer_sperren, "seit": None}
    if wer_sperren:
        return {"stufe": "allgemein", "wer": wer_sperren, "seit": None}
    return leer


# ---- PG1: Fortschritt und Warteschlange der KI (für die Fußzeile, die Auftragstafel und die Auftrags-Köpfe) -----------

def fortschritt(b: dict | None, jetzt_=None) -> dict:
    """Aufbereiteter Fortschritt aus dem Feld „bearbeitung“ (ohne Qt, ohne Gültigkeitsprüfung).

    Rückgabe {wer, seit, gemeldet, schritt, nr, von, prozent, anteil (0..1 oder None = unbestimmt), still_min (Minuten
    ohne Meldung, wenn ≥ STILL_MIN, sonst None), schritte}."""
    from core.dienste import nachtbetrieb as nb
    b = b if isinstance(b, dict) else {}
    t = jetzt_ or nb.jetzt()
    nr, von, prozent = b.get("nr"), b.get("von"), b.get("prozent")
    anteil = None
    if isinstance(prozent, (int, float)) and not isinstance(prozent, bool):
        anteil = max(0.0, min(1.0, float(prozent) / 100))
    elif isinstance(nr, int) and isinstance(von, int) and von > 0:
        anteil = max(0.0, min(1.0, (nr - 0.5) / von))      # „Schritt 3 von 6“: mitten im dritten Schritt
    gem = nb._zeit(b.get("gemeldet") or b.get("seit"))
    still = None
    if gem is not None:
        m = int((t - gem).total_seconds() // 60)
        still = m if m >= STILL_MIN else None
    return {"wer": b.get("wer") or "", "seit": b.get("seit"), "gemeldet": b.get("gemeldet") or b.get("seit"),
            "schritt": b.get("schritt") or "", "nr": nr, "von": von, "prozent": prozent, "anteil": anteil,
            "still_min": still, "schritte": list(b.get("schritte") or [])}


# Reihenfolge der Warteschlange wie Regel 4 der Modellbau-Session: zurück mit Wünschen, vorab mit Wünschen (VL1),
# freigegeben, Eingang
KI_REIHENFOLGE = ("zurueck", "vorab", "freigegeben", "eingang")


def vorab_mit_wuenschen(a: dict | None) -> bool:
    """VL1: Vorab geliefert, und Timo hat Wünsche zur Weiterarbeit geschickt (Arbeit für die KI)."""
    return bool(a) and a.get("status") == "vorab" and bool(a.get("vorab_wuensche"))


def _fuer_ki(a: dict) -> bool:
    """Wartet der Auftrag auf die KI-Sitzung? Weg „Skript“ immer; „Bei der KI“ (zurück) auch beim Weg „KI“ –
    freigegebene KI-Aufträge knetet dagegen das Programm selbst, Hand/Fremd macht niemand. VL1: „vorab“ nur mit Wünschen
    (ohne Wünsche ruht die Arbeit, bis Timo welche schickt)."""
    weg = a.get("weg") or "ki"
    if ist_geparkt(a):                     # PK1: Geparktes bearbeitet niemand
        return False
    if a.get("status") == "vorab":
        return weg in ("ki", "skript") and vorab_mit_wuenschen(a)
    if weg == "skript":
        return True
    return weg == "ki" and a.get("status") == "zurueck"


def ki_warteschlange(projekt_ids=None, jetzt_=None, sperren: list[dict] | None = None) -> dict:
    """Woran arbeitet die KI, was kommt als Nächstes? Über alle Projekte (oder ``projekt_ids``), nur lesen.

    Rückgabe {"in_arbeit": [...], "als_naechstes": [...]} – je Eintrag projekt, id, titel, bereich, modell, status, weg
    und (in Arbeit) die Felder aus ``fortschritt``. In Arbeit = gültiges Feld „bearbeitung“ oder Status „in_arbeit“ beim
    Weg „Skript“ (dann ohne Fortschritt, „wer“ aus den Wach-Sperren)."""
    from core.dienste import nachtbetrieb as nb
    t = jetzt_ or nb.jetzt()
    if projekt_ids is None:
        try:
            projekt_ids = [p["id"] for p in projekte.liste()]
        except OSError:
            projekt_ids = []
    if sperren is None:
        try:
            sperren = nb.gueltige_sperren()
        except OSError:
            sperren = []
    wer_sperren = ", ".join(str(s.get("wer")) for s in sperren if s.get("wer"))
    in_arbeit, wartend = [], []
    for pid in projekt_ids:
        for name, _text, a in _alle(pid):
            st = a.get("status")
            if st in _FERTIG:
                continue
            kopf = {"projekt": pid, "id": name.split("_", 1)[-1], "titel": a.get("titel") or a.get("id") or "",
                    "bereich": a.get("bereich"), "modell": a.get("modell"), "status": st, "weg": a.get("weg") or "ki",
                    "ordner": name}
            b = a.get("bearbeitung")
            if ist_geparkt(a):             # PK1: geparkt – weder in Arbeit noch als Nächstes
                continue
            if bearbeitung_gilt(b, t):
                in_arbeit.append({**kopf, **fortschritt(b, t), "gemeldet_fehlt": False})
            elif st == "in_arbeit" and kopf["weg"] == "skript":
                in_arbeit.append({**kopf, **fortschritt({"wer": wer_sperren}, t), "gemeldet_fehlt": True})
            elif st in KI_REIHENFOLGE and _fuer_ki(a):
                wartend.append(kopf)
    in_arbeit.sort(key=lambda e: (str(e.get("seit") or ""), e["projekt"], e["ordner"]))
    wartend.sort(key=lambda e: (KI_REIHENFOLGE.index(e["status"]), e["projekt"], e["ordner"]))
    return {"in_arbeit": in_arbeit, "als_naechstes": wartend}
