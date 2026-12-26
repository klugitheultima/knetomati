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
Das Ton-Objekt bekommt ``bezug`` {modell, clip}. Ohne Qt.

AU4 (3D-Welt): ``wiedergabe`` liefert je Clip die Ereignisse mit den **lokalen** Master-Dateien (ton.wav je Variante),
damit die Clip-Leiste den Ton beim Abspielen synchron mitspielen kann; ``ton_auswahl`` die Töne für den Dialog „Ton
zuordnen“ (passender Bezug zuerst), ``neue_id`` eine stabile, freie Ereignis-ID.

AU5: Zustände (``zustand_namen``, ``zustand_kandidaten``) für Töne beim Umschalten, ``pruefpunkte`` (Punkt „Ton-Beilage“
der Prüfliste) und ``hinweis_abgenommen`` für den Dialog.
"""
from __future__ import annotations

from pathlib import Path

from core.dienste import _datei as d

DATEI = "ton.json"
ARTEN = ("einmal", "start", "stop")
ART_TEXT = {"einmal": "einmal", "start": "Schleife an", "stop": "Schleife aus"}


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


def modell_info(vd, mit_zustaenden: bool = False) -> dict:
    """{clips: {name: dauer_s}, knoten: {name …}} aus modell.glb (leer, wenn es kein GLB gibt). ``mit_zustaenden``
    (AU5): zusätzlich ``zustaende`` = {Schlüssel: Anzeigename} aller Zustände des Modells (siehe ``zustand_namen``)."""
    glb = Path(vd) / "modell.glb"
    if not glb.is_file():
        return {"clips": {}, "knoten": set(), "glb": False, "pfade": [], **({"zustaende": {}} if mit_zustaenden else {})}
    from core.dienste import gelenke, glb as glb_info
    j = glb_info._json_chunk(glb)
    info = {"clips": {c["name"]: c["dauer_s"] for c in gelenke.clips(j)},
            "knoten": {n.get("name") for n in j.get("nodes", []) if n.get("name")}, "glb": True,
            "pfade": knoten_pfade(j)}
    if mit_zustaenden:
        info["zustaende"] = zustand_namen(glb)
    return info


# ---------------------------------------------------------------------------------------------- AU5: Zustände
GRUNDZUSTAENDE = ("ruhe", "intakt")


def zustand_schluessel(x) -> str:
    """Vergleichsschlüssel eines Zustandsnamens: „Tür offen“, „tuer_offen“ und „Tuer-Offen“ sind gleich."""
    return d.slug(str(x or "")) if str(x or "").strip() else ""


def zustand_kandidaten(z: dict | str | None) -> set[str]:
    """Alle Schlüssel, unter denen ein Zustand in ``ton.json`` gemeint sein kann: id, Name und ``zustand`` (Schaden/
    Kennzeichen); „Ruhe“ gilt auch als „intakt“."""
    if z is None:
        return set()
    if isinstance(z, str):
        return {zustand_schluessel(z)} - {""}
    out = {zustand_schluessel(z.get(k)) for k in ("id", "name", "zustand")}
    if z.get("art") == "ruhe":
        out |= set(GRUNDZUSTAENDE)
    return out - {""}


def zustand_namen(glb) -> dict[str, str]:
    """{Schlüssel: Anzeigename} aller Zustände eines Modells: Zustandsleiste (Ruhe, Clip-/Gelenkstellungen, Zustände aus
    der Datei), Schadens- und Kennzeichen-Zustände sowie die des Prüfstands. „ruhe“ und „intakt“ gibt es immer."""
    out = {k: k for k in GRUNDZUSTAENDE}
    glb = Path(glb)
    if not glb.is_file():
        return out
    try:
        from core.dienste import zustaende
        for z in zustaende.ermitteln(glb, mit_schaden=True).get("zustaende") or []:
            for k in zustand_kandidaten(z):
                out.setdefault(k, str(z.get("name") or k))
    except Exception:  # noqa: BLE001 – Zustände sind eine Hilfe
        pass
    try:
        from core.dienste import pruefstand
        for z in pruefstand.schaden_lesen(glb).get("zustaende") or []:
            k = zustand_schluessel(z.get("name"))
            if k:
                out.setdefault(k, str(z.get("name")))
    except Exception:  # noqa: BLE001
        pass
    return out


def knoten_pfade(j: dict) -> list[str]:
    """AU4: lokale Knotenpfade („Wurzel/Tuer“) aller benannten Knoten der Szene, in Baumreihenfolge."""
    nodes = j.get("nodes") or []
    szenen = j.get("scenes") or []
    wurzeln = (szenen[int(j.get("scene") or 0)].get("nodes") if szenen else None) or \
        [i for i in range(len(nodes)) if not any(i in (n.get("children") or []) for n in nodes)]
    out: list[str] = []

    def gehe(i: int, vor: str, tiefe: int):
        if not (0 <= i < len(nodes)) or tiefe > 64:
            return
        name = nodes[i].get("name") or ""
        pfad = f"{vor}/{name}" if vor and name else (name or vor)
        if name:
            out.append(pfad)
        for k in nodes[i].get("children") or []:
            gehe(int(k), pfad, tiefe + 1)
    for w in wurzeln:
        gehe(int(w), "", 0)
    return out


def gegen_modell(daten: dict, info: dict) -> list[str]:
    """Warnungen: Clip fehlt im GLB, zeit_s außerhalb des Clips, Zustand unbekannt (nur wenn ``info`` ``zustaende``
    hat), Knoten unbekannt."""
    return [t for _art, t in befunde_modell(daten, info)]


def befunde_modell(daten: dict, info: dict) -> list[tuple[str, str]]:
    """Wie ``gegen_modell``, aber je Befund mit Art: ``fehler`` (Clip/Zustand fehlt, Zeit außerhalb des Clips) bzw.
    ``hinweis`` (Knoten unbekannt, kein modell.glb)."""
    w: list[tuple[str, str]] = []
    if not info.get("glb"):
        return [("hinweis", "Version ohne modell.glb – Clips und Knoten nicht geprüft")]
    for e in daten.get("ereignisse") or []:
        if not isinstance(e, dict):
            continue
        wo = f"Ereignis {e.get('id', '?')}"
        if e.get("clip") and not e.get("zustand"):
            if e["clip"] not in info["clips"]:
                w.append(("fehler", f"{wo}: Clip „{e['clip']}“ gibt es im Modell nicht"
                          + (f" (vorhanden: {', '.join(sorted(info['clips']))})" if info["clips"] else " (Modell ohne Clips)")))
            elif isinstance(e.get("zeit_s"), (int, float)) and info["clips"][e["clip"]] and \
                    not 0 <= float(e["zeit_s"]) <= float(info["clips"][e["clip"]]) + 1e-6:
                w.append(("fehler", f"{wo}: zeit_s {e['zeit_s']} liegt außerhalb des Clips (0 … {info['clips'][e['clip']]} s)"))
        elif e.get("zustand") and "zustaende" in info and zustand_schluessel(e["zustand"]) not in info["zustaende"]:
            vorhanden = sorted({v for k, v in info["zustaende"].items() if k not in GRUNDZUSTAENDE})
            w.append(("fehler", f"{wo}: Zustand „{e['zustand']}“ gibt es im Modell nicht"
                      + (f" (vorhanden: {', '.join(vorhanden)})" if vorhanden else " (Modell ohne Zustände)")))
        kn = str(e.get("knoten") or "").strip().strip("/")
        if kn and kn not in (".", "") and kn.split("/")[-1] not in info["knoten"]:
            w.append(("hinweis", f"{wo}: Knoten „{kn}“ gibt es im Modell nicht"))
    return w


def toene_pruefen(projekt: str, daten: dict) -> list[str]:
    """AU5: Hinweise zu den Ton-Objekten der Ereignisse (``ton: "ton:<id>"``): gibt es sie, und ist je Variante eine
    Version abgenommen bzw. bereitgestellt? Ereignisse ohne ``ton`` (fremd geschrieben) werden übersprungen."""
    from core.dienste import geraeusche, ton
    out, gesehen = [], set()
    for e in daten.get("ereignisse") or []:
        if not isinstance(e, dict) or not e.get("ton"):
            continue
        tid = ton.ton_id(str(e["ton"]))
        if tid in gesehen:
            continue
        gesehen.add(tid)
        try:
            t = ton.lade(projekt, tid)
        except FileNotFoundError:
            out.append(f"Ton-Objekt „{tid}“ (Ereignis {e.get('id', '?')}) gibt es nicht mehr")
            continue
        name = t.get("name") or tid
        td = ton.ton_pfad(projekt, tid)
        offen = []
        varianten = geraeusche.varianten(projekt, tid) or {}
        for nr, vs in sorted(varianten.items()):
            if not any(ton.manifest_lesen(td / "versionen" / f"v{n}").get("status") in ("abgenommen", "bereitgestellt")
                       for n in vs):
                offen.append(nr)
        if not varianten:
            out.append(f"Ton „{name}“ hat noch keine Version")
        elif offen:
            out.append(f"Ton „{name}“ ist noch nicht abgenommen"
                       + (f" (Variante {', '.join(str(n) for n in offen)})" if len(varianten) > 1 else ""))
    return out


def pruefpunkte(projekt: str | None, version_dir) -> list[dict]:
    """AU5: Eintrag „Ton-Beilage“ für ``versionen.pruefliste`` – leer, wenn die Version keine ``beilagen/ton.json`` hat.

    ok False: kein gültiges JSON, Formatfehler (``ton.beilage_pruefen``), Clip bzw. Zustand fehlt im Modell, Zeitpunkt
    außerhalb des Clips. ok None (Hinweis): Knoten unbekannt, kein modell.glb, Ton-Objekt fehlt oder ist nicht
    abgenommen. Sonst ok True."""
    import json
    from core.dienste import ton
    vd = Path(version_dir)
    p = vd / "beilagen" / DATEI
    if not p.is_file():
        return []
    punkt = "Ton-Beilage"
    try:
        daten = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [{"punkt": punkt, "ok": False, "text": f"beilagen/ton.json ist kein gültiges JSON: {e}"}]
    fehler = list(ton.beilage_pruefen(daten))
    if fehler:
        return [{"punkt": punkt, "ok": False, "text": "Format: " + "; ".join(fehler[:6])
                 + (f" (+{len(fehler) - 6} weitere)" if len(fehler) > 6 else "")}]
    ereignisse = [e for e in daten.get("ereignisse") or [] if isinstance(e, dict)]
    info = modell_info(vd, mit_zustaenden=any(e.get("zustand") for e in ereignisse))
    hinweise = []
    for art, text in befunde_modell(daten, info):
        (fehler if art == "fehler" else hinweise).append(text)
    if projekt:
        try:
            hinweise += toene_pruefen(projekt, daten)
        except Exception as e:  # noqa: BLE001 – Hinweis, kein Abbruch der Prüfliste
            hinweise.append(f"Töne nicht prüfbar: {e}")
    n_clip = sum(1 for e in ereignisse if not e.get("zustand"))
    n_zust = len(ereignisse) - n_clip
    menge = ", ".join(x for x in (f"{n_clip} am Clip" if n_clip else "", f"{n_zust} am Zustand" if n_zust else "") if x)
    kopf = f"{len(ereignisse)} Ton-Ereignis{'se' if len(ereignisse) != 1 else ''}" + (f" ({menge})" if menge else "")
    if fehler:
        return [{"punkt": punkt, "ok": False, "text": f"{kopf}: " + "; ".join(fehler + hinweise)}]
    if hinweise:
        return [{"punkt": punkt, "ok": None, "text": f"{kopf}, Format in Ordnung. Hinweis: " + "; ".join(hinweise)}]
    return [{"punkt": punkt, "ok": True, "text": f"{kopf}: Format, Clips, Zeitpunkte und Zustände passen, alle Töne "
                                                  "abgenommen" if ereignisse else "keine Ereignisse"}]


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


HINWEIS_ABGENOMMEN = ("Diese Version ist schon abgenommen bzw. geliefert – die Beilage kommt erst mit der nächsten "
                      "Bereitstellung ins Paket.")


def hinweis_abgenommen(vd) -> str:
    """AU5: Hinweis für den Dialog „Ton zuordnen“, wenn die Version schon abgenommen bzw. bereitgestellt ist (sonst "")."""
    if vd is None:
        return ""
    man = d.json_lesen(Path(vd) / "manifest.json", {}) or {}
    return HINWEIS_ABGENOMMEN if man.get("status") in ("abgenommen", "bereitgestellt") else ""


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
    warnungen = gegen_modell(daten, modell_info(vd, mit_zustaenden=any(isinstance(e, dict) and e.get("zustand")
                                                                        for e in liste)))
    if not nur_pruefen and (neue or entfernen) and hinweis_abgenommen(vd):
        warnungen.append(HINWEIS_ABGENOMMEN)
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


# ---------------------------------------------------------------------------------------------- AU4: 3D-Welt
def lokale_dateien(projekt: str, tid: str) -> list[str]:
    """Master-Dateien (``ton.wav``) aller Varianten eines Ton-Objekts zum Vorhören – je Variante die neueste nicht
    verworfene Version. Leer, wenn es keine gibt."""
    from core.dienste import geraeusche, ton
    try:
        td = ton.ton_pfad(projekt, tid)
    except FileNotFoundError:
        return []
    out = []
    for _nr, vs in geraeusche.varianten(projekt, tid).items():
        for n in reversed(vs):
            vd = td / "versionen" / f"v{n}"
            if ton.manifest_lesen(vd).get("status") != "verworfen" and (vd / "ton.wav").is_file():
                out.append(str(vd / "ton.wav"))
                break
    return out


def ereignis_text(e: dict, name: str = "") -> str:
    """„Tür knallt · 0,4 s · einmal“ (für Menü, Tooltip, Liste)."""
    wann = (f"Zustand {e['zustand']}" if e.get("zustand") else
            f"bei {float(e.get('zeit_s') or 0):.1f} s".replace(".", ","))
    teile = [name or str(e.get("ton") or e.get("id") or "Ton"), wann, ART_TEXT.get(e.get("art"), str(e.get("art") or ""))]
    if e.get("knoten"):
        teile.append(f"am Knoten {str(e['knoten']).split('/')[-1]}")
    return " · ".join(t for t in teile if t)


def wiedergabe(projekt: str, bereich: str, modell: str, version: int | None = None) -> dict:
    """Ereignisse der Beilage zum Vorhören in der 3D-Ansicht.

    Rückgabe {clips: {clip: [ereignis …]}, zustaende: {zustand: [ereignis …]}, fehlt: [ids ohne lokale Datei]}. Jedes
    Ereignis ist eine Kopie aus ``beilagen/ton.json`` plus ``name`` (des Ton-Objekts), ``tid``, ``lokal`` (Master-Dateien
    der Varianten) und ``bereich_s`` ((start, ende) in s aus loop_start_sample/loop_end_sample, sonst None).
    Je Clip nach ``zeit_s`` sortiert."""
    from core.dienste import ton
    try:
        vd = _version_dir(projekt, bereich, modell, version)
    except (FileNotFoundError, ValueError):
        return {"clips": {}, "zustaende": {}, "fehlt": []}
    daten = lesen(vd)
    clips: dict[str, list[dict]] = {}
    zustaende: dict[str, list[dict]] = {}
    fehlt = []
    namen: dict[str, str] = {}
    for e in daten.get("ereignisse") or []:
        if not isinstance(e, dict):
            continue
        x = dict(e)
        tid = ton.ton_id(str(x.get("ton") or "")) if x.get("ton") else ""
        x["tid"] = tid
        if tid and tid not in namen:
            try:
                namen[tid] = ton.lade(projekt, tid).get("name", tid)
            except FileNotFoundError:
                namen[tid] = tid
        x["name"] = namen.get(tid) or (str(x.get("dateien", [""])[0]).rsplit("/", 1)[-1] if x.get("dateien") else x.get("id", ""))
        x["lokal"] = lokale_dateien(projekt, tid) if tid else []
        if not x["lokal"]:
            fehlt.append(x.get("id"))
        sr = x.get("sample_rate_hz")
        x["bereich_s"] = ((float(x["loop_start_sample"]) / float(sr), float(x["loop_end_sample"]) / float(sr))
                          if sr and x.get("loop_start_sample") is not None and x.get("loop_end_sample") is not None else None)
        if x.get("zustand"):
            zustaende.setdefault(str(x["zustand"]), []).append(x)
        elif x.get("clip") is not None:
            clips.setdefault(str(x["clip"]), []).append(x)
    for liste in clips.values():
        liste.sort(key=lambda e: float(e.get("zeit_s") or 0))
    return {"clips": clips, "zustaende": zustaende, "fehlt": fehlt}


def ton_auswahl(projekt: str, modell: str | None = None, clip: str | None = None) -> list[dict]:
    """Töne für „Ton zuordnen“: alle Ton-Objekte mit mindestens einer Version (keine Stimmen), passende zuerst –
    Bezug = dieser Clip, dann = dieses Modell, dann der Rest nach Name. Je Eintrag aus ``ton.liste`` plus ``passt``
    (2 Clip, 1 Modell, 0 sonst) und ``schleife`` (gespeicherte Schleife vorhanden)."""
    from core.dienste import ton
    out = []
    for t in ton.liste(projekt):
        if not t.get("versionen") or t.get("art") == "stimme":
            continue
        try:
            voll = ton.lade(projekt, t["id"])
        except FileNotFoundError:
            continue
        bz = voll.get("bezug") or {}
        passt = 2 if modell and bz.get("modell") == modell and clip and bz.get("clip") == clip else \
            (1 if modell and bz.get("modell") == modell else 0)
        out.append({**t, "passt": passt, "schleife": bool(voll.get("schleife"))})
    out.sort(key=lambda t: (-t["passt"], str(t.get("name", "")).lower()))
    return out


def neue_id(projekt: str, bereich: str, modell: str, tid: str, clip: str, art: str, version: int | None = None) -> str:
    """Stabile, in der Beilage noch freie Ereignis-ID: ``<ton>_<clip>_<art>`` (bei Bedarf ``_2``, ``_3`` …)."""
    try:
        vorhanden = {e.get("id") for e in lesen(_version_dir(projekt, bereich, modell, version)).get("ereignisse") or []
                     if isinstance(e, dict)}
    except FileNotFoundError:
        vorhanden = set()
    from core.dienste import ton
    basis = d.slug(f"{ton.ton_id(tid)}_{clip}_{art}")
    return d.eindeutig(basis, lambda k: k in vorhanden)
