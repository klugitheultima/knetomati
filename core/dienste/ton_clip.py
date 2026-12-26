"""Ton zum 3D-Clip (AU3): ``beilagen/ton.json`` (format 1) einer 3D-Version schreiben bzw. prüfen.

Format der Spiel-Session (siehe ``ton.beilage_pruefen``)::

    {"format": 1, "ereignisse": [
        {"id": "<stabil>", "clip": "<Clipname>", "zeit_s": 0.0,        # oder statt clip/zeit_s: "zustand": "<name>"
         "knoten": "<lokaler Knotenpfad im GLB>", "dateien": ["<relativer ZIP-Pfad>", …],
         "art": "einmal" | "start" | "stop", "loop_id": "<bei Schleifen>",
         "loop_start_sample": …, "loop_end_sample": …, "sample_rate_hz": …}]}    # optional

``ton_an_clip`` hängt ein Ton-Objekt (alle Varianten) an einen Clip bzw. Zustand: ``dateien`` sind die Lieferpfade der
Varianten nach dem Projektprofil (``ton.lieferpfad``, z. B. ``…_{nr}.ogg``). Zusätzlich zur Formatprüfung wird gegen das
Modell geprüft (gibt es den Clip, liegt ``zeit_s`` im Clip, gibt es den Knoten?) – das sind Warnungen, keine Fehler.
Das Ton-Objekt bekommt ``bezug`` {modell, clip}. Ohne Qt; die App bekommt später einen Knopf in der 3D-Welt.
"""
from __future__ import annotations

from pathlib import Path

from core.dienste import _datei as d

DATEI = "ton.json"


def _version_dir(projekt: str, bereich: str, modell: str, version: int | None) -> Path:
    from core.dienste import projekte
    md = projekte.modell_pfad(projekt, bereich, modell)
    vs = projekte.versionen_liste(md)
    if not vs:
        raise FileNotFoundError(f"{modell} hat noch keine Version")
    n = int(version) if version is not None else vs[-1]
    vd = md / "versionen" / f"v{n}"
    if not vd.is_dir():
        raise FileNotFoundError(f"Version nicht gefunden: {modell} v{n}")
    return vd


def lesen(vd) -> dict:
    """Beilage der Version (leer: {format: 1, ereignisse: []})."""
    p = Path(vd) / "beilagen" / DATEI
    j = d.json_lesen(p, {}) if p.is_file() else None
    if not isinstance(j, dict):
        return {"format": 1, "ereignisse": []}
    j.setdefault("ereignisse", [])
    return j


def modell_info(vd) -> dict:
    """{clips: {name: dauer_s}, knoten: {name …}} aus modell.glb (leer, wenn es kein GLB gibt)."""
    glb = Path(vd) / "modell.glb"
    if not glb.is_file():
        return {"clips": {}, "knoten": set(), "glb": False}
    from core.dienste import gelenke, glb as glb_info
    j = glb_info._json_chunk(glb)
    return {"clips": {c["name"]: c["dauer_s"] for c in gelenke.clips(j)},
            "knoten": {n.get("name") for n in j.get("nodes", []) if n.get("name")}, "glb": True}


def gegen_modell(daten: dict, info: dict) -> list[str]:
    """Warnungen: Clip fehlt im GLB, zeit_s außerhalb des Clips, Knoten unbekannt."""
    w = []
    if not info.get("glb"):
        return ["Version ohne modell.glb – Clips und Knoten nicht geprüft"]
    for e in daten.get("ereignisse") or []:
        if not isinstance(e, dict):
            continue
        wo = f"Ereignis {e.get('id', '?')}"
        if e.get("clip"):
            if e["clip"] not in info["clips"]:
                w.append(f"{wo}: Clip „{e['clip']}“ gibt es im Modell nicht"
                         + (f" (vorhanden: {', '.join(sorted(info['clips']))})" if info["clips"] else " (Modell ohne Clips)"))
            elif isinstance(e.get("zeit_s"), (int, float)) and info["clips"][e["clip"]] and \
                    not 0 <= float(e["zeit_s"]) <= float(info["clips"][e["clip"]]) + 1e-6:
                w.append(f"{wo}: zeit_s {e['zeit_s']} liegt außerhalb des Clips (0 … {info['clips'][e['clip']]} s)")
        kn = str(e.get("knoten") or "").strip().strip("/")
        if kn and kn not in (".", "") and kn.split("/")[-1] not in info["knoten"]:
            w.append(f"{wo}: Knoten „{kn}“ gibt es im Modell nicht")
    return w


def dateien_des_tons(projekt: str, tid: str) -> list[str]:
    """Lieferpfade (relativ, nach Projektprofil) aller Varianten eines Ton-Objekts – je Variante die neueste nicht
    verworfene Version."""
    from core.dienste import geraeusche, ton
    t = ton.lade(projekt, tid)
    art = t.get("art", "sfx")
    lief = ton.profil(projekt)["lieferung"].get(art) or ton.LIEFERUNG_STANDARD["sfx"]
    endung = {"ogg": "ogg", "flac": "flac", "mp3": "mp3"}.get(str(lief.get("format")).lower(), "wav")
    td = ton.ton_pfad(projekt, tid)
    out = []
    for _nr, vs in geraeusche.varianten(projekt, tid).items():
        for n in reversed(vs):
            man = ton.manifest_lesen(td / "versionen" / f"v{n}")
            if man.get("status") != "verworfen":
                out.append(ton.lieferpfad(projekt, man, endung, t))
                break
    if not out:
        raise ValueError(f"Ton „{t.get('name', tid)}“ hat noch keine (nicht verworfene) Version")
    return out


def ereignis_bauen(projekt: str, ton_: str, clip: str | None = None, zeit_s: float | None = None,
                   zustand: str | None = None, knoten: str = "", art: str = "einmal", loop_id: str | None = None,
                   id: str | None = None) -> dict:
    from core.dienste import ton
    tid = ton.ton_id(ton_)
    t = ton.lade(projekt, tid)
    e = {"id": id or d.slug(f"{tid}_{clip or zustand or 'ton'}"), "knoten": str(knoten or ""),
         "dateien": dateien_des_tons(projekt, tid), "art": art, "ton": ton.schluessel(tid)}
    if zustand:
        e["zustand"] = str(zustand)
    else:
        e["clip"] = str(clip or "")
        e["zeit_s"] = round(float(zeit_s or 0.0), 4)
    if art in ("start", "stop"):
        e["loop_id"] = loop_id or d.slug(f"{tid}_schleife")
    elif loop_id:
        e["loop_id"] = loop_id
    sch = t.get("schleife") or (t.get("manifest") or {}).get("schleife")
    if art == "start" and isinstance(sch, dict) and sch.get("loop_end_sample") is not None:
        e.update({k: sch[k] for k in ("loop_start_sample", "loop_end_sample", "sample_rate_hz") if k in sch})
    return e


def ton_an_clip(projekt: str, bereich: str, modell: str, version: int | None = None, ton: str | None = None,
                clip: str | None = None, zeit_s: float | None = None, zustand: str | None = None, knoten: str = "",
                art: str = "einmal", loop_id: str | None = None, id: str | None = None,
                ereignisse: list[dict] | None = None, entfernen: list[str] | None = None,
                nur_pruefen: bool = False) -> dict:
    """``beilagen/ton.json`` einer 3D-Version ergänzen bzw. prüfen.

    - ``ton`` (+ ``clip``/``zeit_s`` oder ``zustand``, ``knoten``, ``art``, ``loop_id``, ``id``): ein Ereignis aus einem
      Ton-Objekt bauen und hinzufügen (gleiche ``id`` wird ersetzt).
    - ``ereignisse``: fertige Ereignisse übernehmen (ebenfalls nach ``id`` ersetzen).
    - ``entfernen``: Ereignisse mit diesen IDs löschen.
    - ``nur_pruefen``: nichts schreiben, nur prüfen (ohne weitere Angaben: die vorhandene Beilage).

    Rückgabe {pfad, daten, fehler [Format], warnungen [Modell], geschrieben}."""
    from core.dienste import ton as ton_dienst
    vd = _version_dir(projekt, bereich, modell, version)
    daten = lesen(vd)
    daten["format"] = ton_dienst.BEILAGE_FORMAT
    liste = [e for e in daten.get("ereignisse") or [] if not (isinstance(e, dict) and e.get("id") in set(entfernen or []))]
    neue = [dict(e) for e in (ereignisse or []) if isinstance(e, dict)]
    if ton:
        neue.append(ereignis_bauen(projekt, ton, clip, zeit_s, zustand, knoten, art, loop_id, id))
    for e in neue:
        liste = [x for x in liste if not (isinstance(x, dict) and x.get("id") == e.get("id"))] + [e]
    daten["ereignisse"] = liste
    fehler = ton_dienst.beilage_pruefen(daten)
    warnungen = gegen_modell(daten, modell_info(vd))
    man = d.json_lesen(vd / "manifest.json", {}) or {}
    if man.get("status") in ("abgenommen", "bereitgestellt") and not nur_pruefen and (neue or entfernen):
        warnungen.append("Diese Version ist schon abgenommen bzw. geliefert – die Beilage kommt erst mit der nächsten "
                         "Bereitstellung ins Paket.")
    geschrieben = False
    if not nur_pruefen and not fehler and (neue or entfernen):
        ton_dienst.beilage_schreiben(vd, daten)
        geschrieben = True
        if ton:
            try:
                ton_dienst.speichern(projekt, ton, bezug={"modell": modell, "bereich": bereich,
                                                          **({"clip": clip} if clip else {}),
                                                          **({"zustand": zustand} if zustand else {})})
            except FileNotFoundError:
                pass
    return {"pfad": str(vd / "beilagen" / DATEI), "version": int(vd.name[1:]), "daten": daten, "fehler": fehler,
            "warnungen": warnungen, "geschrieben": geschrieben}
