"""Vorbereitung lesen und umsetzen: alles, was eine KI-Session zu einem Modell braucht."""
from __future__ import annotations

import io
from pathlib import Path

from core.dienste import _datei as d
from core.dienste import auftraege, import_dateien, projekte, versionen

_BILD_ENDUNGEN = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def _quellen(md: Path) -> list[dict]:
    out = []
    for q in d.json_lesen(md / "quellen" / "quellen.json", []):
        p = md / "quellen" / q["datei"]
        e = dict(q)
        e["pfad"] = str(p)
        e["markierungen"] = d.json_lesen(md / "quellen" / f"{q['datei']}.markierungen.json", [])
        out.append(e)
    return out


def _eingabebild(md: Path, mj: dict, quellen: list[dict]):
    if mj.get("eingabe") and (md / "quellen" / mj["eingabe"]).is_file():
        return md / "quellen" / mj["eingabe"]
    for q in reversed(quellen):
        if q.get("art") == "ki_eingabe" and Path(q["pfad"]).is_file():
            return Path(q["pfad"])
    for q in quellen:
        if Path(q["pfad"]).suffix.lower() in _BILD_ENDUNGEN and Path(q["pfad"]).is_file():
            return Path(q["pfad"])
    return None


def modell_lesen(projekt: str, bereich: str, modell: str) -> dict:
    md = projekte.modell_pfad(projekt, bereich, modell)
    mj = d.json_lesen(md / "modell.json")
    quellen = _quellen(md)
    vers = []
    for n in projekte.versionen_liste(md):
        vd = md / "versionen" / f"v{n}"
        try:
            man = versionen.manifest_lesen(vd)
        except FileNotFoundError:
            man = None
        vers.append({"version": n, "pfad": str(vd), "manifest": man,
                     "markierungen": versionen.markierungen_lesen(vd),
                     "vorschau": [str(x) for x in sorted((vd / "vorschau").glob("*.png"))]
                     if (vd / "vorschau").is_dir() else []})
    bilder = []
    eingabe = _eingabebild(md, mj, quellen)
    if eingabe:
        bilder.append(str(eingabe))
    for v in reversed(vers):
        if v["vorschau"]:
            bilder.append(v["vorschau"][0])
            break
    return {"projekt": projekt, "bereich": bereich, "modell": mj, "pfad": str(md),
            "einstellungen": mj.get("einstellungen", {}), "anweisung": mj.get("anweisung", ""),
            "eingabe": str(eingabe) if eingabe else None,
            # Mehrere Bilder (Ansichten vorn/seitlich …): geknetet wird nur das Hauptbild (= eingabe), die übrigen sind Vorlage
            "ansichten": [{"datei": q["datei"], "pfad": q["pfad"], "ansicht": q.get("ansicht", ""),
                           "hauptbild": bool(eingabe) and Path(q["pfad"]) == Path(eingabe)}
                          for q in quellen if Path(q["pfad"]).suffix.lower() in _BILD_ENDUNGEN and Path(q["pfad"]).is_file()],
            "quellen": quellen, "versionen": vers,
            "auftraege": [a for a in auftraege.liste(projekt) if a.get("modell") == modell],
            "bilder": bilder[:2]}


def bild_klein(pfad, max_kante: int = 1024) -> bytes:
    """Bild als PNG-Bytes, längste Kante höchstens max_kante (Pillow)."""
    from PIL import Image
    with Image.open(pfad) as im:
        im.load()
        if max(im.size) > max_kante:
            im.thumbnail((max_kante, max_kante))
        if im.mode not in ("RGB", "RGBA", "L"):
            im = im.convert("RGBA")
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return buf.getvalue()


def auftrag_freigeben(projekt: str, auftrag_id: str, einstellungen=None, anweisung=None) -> dict:
    a = auftraege.lade(projekt, auftrag_id)
    if a["status"] in ("verworfen", "bereitgestellt", "zusammengefuehrt"):
        raise ValueError(f"Auftrag im Status {a['status']} kann nicht freigegeben werden")
    if a.get("bereich") and a.get("modell") and (einstellungen is not None or anweisung is not None):
        try:
            md = projekte.modell_pfad(projekt, a["bereich"], a["modell"])
        except FileNotFoundError:
            md = None
        if md is not None:
            neu = {}
            if einstellungen is not None:
                neu["einstellungen"] = {**d.json_lesen(md / "modell.json").get("einstellungen", {}), **einstellungen}
            if anweisung is not None:
                neu["anweisung"] = anweisung
            projekte.modell_speichern(projekt, a["bereich"], a["modell"], neu)
    if anweisung is not None:
        auftraege.aendern(projekt, auftrag_id, beschreibung=anweisung)
    return auftraege.status_setzen(projekt, auftrag_id, "freigegeben", "über MCP freigegeben")


def bild_bearbeitet_ablegen(projekt: str, bereich: str, modell: str, pfad, notiz: str = "") -> dict:
    e = import_dateien.importieren(projekt, bereich, modell, pfad, "ki_eingabe", herkunft="ki-bearbeitet")
    md = projekte.modell_pfad(projekt, bereich, modell)
    qj = md / "quellen" / "quellen.json"
    daten = d.json_lesen(qj)
    for q in daten:
        if q["datei"] == e["datei"]:
            q["notiz"] = notiz
            e["notiz"] = notiz
    d.json_schreiben(qj, daten)
    projekte.modell_speichern(projekt, bereich, modell, {"eingabe": e["datei"]})
    return e


def markierung_erledigt(projekt: str, bereich: str, modell: str, nr: int, version=None, notiz: str = "",
                        bild=None) -> dict:
    """3D-Markierung (version angegeben) oder Bildmarkierung (sonst; optional `bild` = Quelldatei)."""
    md = projekte.modell_pfad(projekt, bereich, modell)
    if version is not None:
        vd = projekte.version_pfad(projekt, bereich, modell, version)
        if not versionen.markierung_erledigt(vd, nr, True, notiz):
            raise ValueError(f"Markierung {nr} in v{version} nicht gefunden")
        return {"art": "3d", "version": version, "nr": nr, "erledigt": True}
    dateien = [md / "quellen" / f"{bild}.markierungen.json"] if bild else \
        sorted((md / "quellen").glob("*.markierungen.json"))
    for f in dateien:
        if not f.is_file():
            continue
        liste = d.json_lesen(f)
        treffer = [m for m in liste if m.get("nr") == nr]
        if treffer:
            for m in treffer:
                m["erledigt"] = True
                if notiz:
                    m["notiz"] = notiz
            d.json_schreiben(f, liste)
            return {"art": "bild", "bild": f.name[:-len(".markierungen.json")], "nr": nr, "erledigt": True}
    raise ValueError(f"Bildmarkierung {nr} nicht gefunden")


def version_bewerten(projekt: str, bereich: str, modell: str, version=None, auftrag=None) -> dict:
    md = projekte.modell_pfad(projekt, bereich, modell)
    vs = projekte.versionen_liste(md)
    if version is None:
        if not vs:
            raise ValueError("Noch keine Version vorhanden")
        version = vs[-1]
    vd = projekte.version_pfad(projekt, bereich, modell, version)
    if auftrag is None:
        passend = [a for a in auftraege.liste(projekt) if a.get("modell") == modell
                   and a["status"] not in ("verworfen", "zusammengefuehrt")]
        auftrag = passend[-1]["id"] if passend else None
    pl = versionen.pruefliste(projekt, auftrag, vd)
    try:
        status = versionen.manifest_lesen(vd).get("status")
    except FileNotFoundError:
        status = None
    from core.dienste import lizenzen
    try:
        lz = lizenzen.zusammenfassung(versionen.manifest_lesen(vd).get("lizenz"), md)
    except FileNotFoundError:
        lz = lizenzen.zusammenfassung(None, md)
    return {"version": version, "auftrag": auftrag, "manifest_status": status, "pruefliste": pl,
            "lizenz": {"stufe": lz["stufe"], "kurz": lz["kurz"], "hinweis": lz["text"]},
            "hinweis": "Abnehmen kann nur Timo in der App."}
