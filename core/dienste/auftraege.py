"""Aufträge: auftrag.json ist die Wahrheit, auftrag.md die lesbare Fassung."""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from core.dienste import _datei as d
from core.dienste import projekte

STATUS = ("eingang", "freigegeben", "in_arbeit", "abnahme", "bereitgestellt", "zurueck", "verworfen")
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
         f"nacht: {'ja' if a.get('nacht') else 'nein'}", "",
         "## Was", "", a.get("beschreibung", ""), "", "## Maße", ""]
    for m in a.get("masse", []):
        w = _zahl(m["wert"]) + (f"–{_zahl(m['wert2'])}" if m.get("wert2") is not None else "")
        art = m.get("art", "genau")
        z.append(f"- {m['was']}: {w} {m.get('einheit', 'm')}" + (f" ({art})" if art != "genau" else ""))
    z += _arten_md(a.get("arten"))
    z += ["", "## Vorgaben", ""]
    if a.get("max_dreiecke"):
        z.append(f"- max_dreiecke: {a['max_dreiecke']}")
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


def _speichern(p: Path, a: dict) -> dict:
    d.json_schreiben(p / "auftrag.json", a)
    d.schreiben(p / "auftrag.md", _md(a))
    return a


def liste(projekt_id: str, status=None) -> list[dict]:
    out = []
    wurzel = _dir(projekt_id)
    if wurzel.is_dir():
        for p in sorted(wurzel.iterdir()):
            if p.is_dir() and (p / "auftrag.json").is_file():
                a = d.json_lesen(p / "auftrag.json")
                if status is None or a.get("status") == status:
                    out.append(a)
    return out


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
        masse.append({"was": m["was"], "wert": m["wert"], "wert2": m.get("wert2"),
                      "einheit": m.get("einheit", "m"), "art": art})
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
    if daten.get("teile_fehler"):
        a["notiz"] = daten["teile_fehler"]
    p = wurzel / f"{date.today().isoformat()}_{aid}"
    (p / "anhaenge").mkdir(parents=True, exist_ok=True)
    return _speichern(p, a)


def lade(projekt_id: str, auftrag_id: str) -> dict:
    return d.json_lesen(_finde(projekt_id, auftrag_id) / "auftrag.json")


def markdown(projekt_id: str, auftrag_id: str) -> str:
    return (_finde(projekt_id, auftrag_id) / "auftrag.md").read_text(encoding="utf-8")


def aendern(projekt_id: str, auftrag_id: str, **felder) -> dict:
    p = _finde(projekt_id, auftrag_id)
    a = d.json_lesen(p / "auftrag.json")
    a.update(felder)
    return _speichern(p, a)


def status_setzen(projekt_id: str, auftrag_id: str, status: str, notiz: str = "", arten=None) -> dict:
    """``arten``: was sich ändern soll (siehe AENDERUNGEN); steht dann im Verlaufseintrag und als aktueller Stand im Auftrag."""
    if status not in STATUS:
        raise ValueError(f"Unbekannter Status: {status}")
    p = _finde(projekt_id, auftrag_id)
    a = d.json_lesen(p / "auftrag.json")
    a["status"] = status
    eintrag = {"zeit": d.jetzt(), "status": status, "notiz": notiz}
    if arten is not None:
        eintrag["arten"] = arten_normal(arten)
        if eintrag["arten"]:
            a["arten"] = eintrag["arten"]
        else:
            a.pop("arten", None)
    a.setdefault("verlauf", []).append(eintrag)
    if notiz:
        a["notiz"] = notiz
    return _speichern(p, a)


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
# Je früher in dieser Liste, desto eher gilt ein Auftrag als „der“ Auftrag eines Modells
_AKTIV = ("in_arbeit", "freigegeben", "zurueck", "eingang", "abnahme", "bereitgestellt")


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
    """Der Auftrag, der zu einem Modell gehört: der laufende/offene zuerst, bei Gleichstand der neueste. Sonst None."""
    passend = [a for a in liste(projekt_id) if a.get("bereich") == bereich_id and a.get("modell") == modell_id
               and a.get("status") in _AKTIV]
    if not passend:
        return None
    passend.sort(key=lambda a: (-_AKTIV.index(a.get("status")), a.get("erstellt", "")))
    return passend[-1]


# ---- Wer arbeitet gerade daran? (KI-Sitzungen, die per Skript bauen) ---------------------------------------

def bearbeitung_setzen(projekt_id: str, auftrag_id: str, wer: str, bis=None) -> dict:
    """Optionales Feld „bearbeitung“ = {wer, seit, bis}: eine KI-Sitzung meldet „ich baue gerade an diesem Auftrag“.

    ``bis``: ISO-Zeit, Minuten (Zahl) oder None (dann gilt es höchstens 12 h ab „seit“, wie bei Wach-Sperren).
    Ändert den Status nicht – das bleibt Timos bzw. des Programms Sache."""
    from datetime import timedelta
    from core.dienste import nachtbetrieb as nb
    if not str(wer or "").strip():
        raise ValueError("„wer“ fehlt")
    t = nb.jetzt()
    if isinstance(bis, (int, float)) and not isinstance(bis, bool):
        bis_t = t + timedelta(minutes=float(bis))
    elif bis:
        bis_t = nb._zeit(bis)
        if bis_t is None:
            raise ValueError(f"„bis“ ist keine ISO-Zeit: {bis}")
    else:
        bis_t = None
    return aendern(projekt_id, auftrag_id,
                   bearbeitung={"wer": str(wer).strip(), "seit": nb._iso(t), "bis": nb._iso(bis_t) if bis_t else None})


def bearbeitung_beenden(projekt_id: str, auftrag_id: str) -> dict:
    p = _finde(projekt_id, auftrag_id)
    a = d.json_lesen(p / "auftrag.json")
    a.pop("bearbeitung", None)
    return _speichern(p, a)


_FERTIG = ("abnahme", "bereitgestellt", "verworfen")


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
    if isinstance(b, dict) and b.get("wer") and nb.sperre_pruefen(b)[0]:
        return {"stufe": "auftrag", "wer": [str(b["wer"])], "seit": b.get("seit")}
    if auftrag.get("status") == "in_arbeit" and auftrag.get("weg") == "skript":
        return {"stufe": "auftrag", "wer": wer_sperren, "seit": None}
    if wer_sperren:
        return {"stufe": "allgemein", "wer": wer_sperren, "seit": None}
    return leer
