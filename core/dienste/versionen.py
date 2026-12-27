"""Versionen: Manifest, Markierungen, Prüfliste."""
from __future__ import annotations

from pathlib import Path

from core.dienste import _datei as d
from core.dienste import glb, projekte, versionsschutz

_TOL = 0.10            # Maße: ±10 %, wenn der Auftrag nichts anderes sagt (Konzept; Maß- oder Auftragsfeld „toleranz“)
_FAKTOR = {"m": 1.0, "cm": 0.01, "mm": 0.001}


VersionGeschuetzt = versionsschutz.VersionGeschuetzt


def manifest_schreiben(version_dir, daten: dict, *, ueberschreiben: bool = False, grund: str = "") -> None:
    """Version ablegen: Manifest schreiben (immer der letzte Schritt) und danach die Datendateien schreibgeschützt
    machen (VS1, ``versionsschutz``). Liegt schon ein Manifest da, ist die Version abgelegt: dann nur mit
    ``ueberschreiben=True`` (vorher Sicherung der ganzen Version im Papierkorb, nicht bei abgenommenen Versionen).
    Erlaubt bleibt das Fortschreiben desselben Manifests (gelesen, ergänzt, zurückgeschrieben: gleiches ``erstellt``
    und gleiche ``version``) – wie ``manifest_aendern``, mit dem Felder einzeln geändert werden."""
    vd = Path(version_dir)
    if versionsschutz.ist_abgelegt(vd) and not versionsschutz.ist_fortschreibung(vd, daten):
        if not ueberschreiben:
            raise VersionGeschuetzt(
                f"{vd.parent.parent.name} {vd.name} ist schon abgelegt (manifest.json vorhanden) und wird nicht "
                "überschrieben. Lege eine neue Version an (projekte.neue_version) – oder, nur für eine eigene, noch "
                "nicht abgenommene Version: versionsschutz.ersetzen_vorbereiten(vd, grund) bzw. "
                "manifest_schreiben(…, ueberschreiben=True, grund=…) mit Sicherung im Papierkorb.")
        if versionsschutz._status(vd) in versionsschutz.EINGEFROREN:
            raise VersionGeschuetzt(f"{vd.parent.parent.name} {vd.name} ist abgenommen und damit eingefroren.")
        versionsschutz.sichern(vd, grund or "Manifest überschrieben")
    from core.dienste import bauplan
    bauplan.bei_ablage(vd, daten)      # WB1: Erzeuger-Skripte nach erzeuger/ (wenn der Ablage-Weg sie kennt), nie ein Fehler
    d.json_schreiben(vd / "manifest.json", daten)
    versionsschutz.schuetzen(vd)


def manifest_lesen(version_dir) -> dict:
    return d.json_lesen(Path(version_dir) / "manifest.json")


def manifest_aendern(version_dir, **felder) -> dict:
    """Einzelne Felder ändern (Status, Abnahme, Anmerkung …) – manifest.json bleibt dafür beschreibbar."""
    m = manifest_lesen(version_dir)
    m.update(felder)
    d.json_schreiben(Path(version_dir) / "manifest.json", m)
    return m


def markierungen_lesen(version_dir) -> list:
    return d.json_lesen(Path(version_dir) / "markierungen.json", [])


def markierung_hinzu(version_dir, text: str, punkt=None, kamera=None, arten=None, pose: dict | None = None,
                     zustand: str | None = None, bild: str | None = None, vorbilder=None) -> dict:
    """``punkt`` None = allgemeiner Wunsch ohne Stelle am Modell: gespeichert ohne ``punkt``, mit ``allgemein: true``
    (alte Einträge haben immer einen Punkt und kein ``allgemein`` – Leser prüfen ``m.get("punkt")``).
    ``kamera`` ist optional (Blickwinkel beim Wünschen). ``arten``: was sich ändern soll (Liste aus auftraege.AENDERUNGEN, z. B. ["oberflaeche"]); fehlt bei alten Markierungen.
    ``pose``: Zustand, in dem das Modell beim Markieren stand (z. B. {"name": "Ausgefahren", "clip": …, "stelle": "ende"},
    siehe core.dienste.zustaende.pose_von); fehlt in Ruhe und bei alten Markierungen. Aus dem Prüfstand: Gelenkstellungen
    ({"art": "gelenke", "gelenke": {…}}) bzw. Clip und Zeit ({"art": "clip", "clip": …, "zeit": …}), ``quelle: "pruefstand"``.
    ``zustand``: Schadenszustand (intakt, beschaedigt, eingedrueckt, umgeknickt, platt, zerbrochen); fehlt bei intakt.
    ``bild``: Bildausschnitt der 3D-Ansicht, relativ zum Versionsordner (z. B. "markierungen/wunsch_….png").
    ``vorbilder`` (BW1): Pfade zu Vorbild-Bildern von Timo („so sieht das aus“); sie werden als Kopie nach
    ``wunschbilder/vorbild_m<nr>_<i>.png|jpg`` gelegt und relativ im Eintrag gemerkt (``vorbilder``)."""
    liste = markierungen_lesen(version_dir)
    eintrag = {"nr": max([m["nr"] for m in liste], default=0) + 1, "text": text}
    if punkt is not None:
        eintrag["punkt"] = [float(x) for x in punkt]
    else:
        eintrag["allgemein"] = True
    if isinstance(kamera, dict) and kamera.get("pos") and kamera.get("ziel"):
        eintrag["kamera"] = {"pos": list(kamera.get("pos", [])), "ziel": list(kamera.get("ziel", []))}
        if kamera.get("ego"):
            eintrag["kamera"]["ego"] = True          # Ego-Kamera (Augenhöhe 1,7 m): pos = Auge
    elif punkt is not None:
        eintrag["kamera"] = {"pos": list((kamera or {}).get("pos", [])), "ziel": list((kamera or {}).get("ziel", []))}
    eintrag["erledigt"] = False
    if arten:
        eintrag["arten"] = [str(a) for a in arten]
    if isinstance(pose, dict) and pose:
        eintrag["pose"] = {k: pose[k] for k in ("id", "name", "art", "clip", "zeit", "stelle", "gelenke", "quelle")
                           if pose.get(k) is not None}
    if zustand and zustand != "intakt":
        eintrag["zustand"] = str(zustand)
    if bild:
        eintrag["bild"] = str(bild)
    vb = vorbilder_ablegen(version_dir, eintrag["nr"], vorbilder)
    if vb:
        eintrag["vorbilder"] = vb
    liste.append(eintrag)
    d.json_schreiben(Path(version_dir) / "markierungen.json", liste)
    from core.dienste import runden
    runden.bei_markierung(version_dir)         # RU1: Markieren hält eine laufende Bewertungsrunde offen
    return eintrag


VORBILD_KANTE = 1600                      # Vorbild-Bilder: höchstens so viele Pixel an der langen Kante


def vorbilder_ablegen(version_dir, nr, quellen) -> list[str]:
    """BW1: Vorbild-Bilder als Kopie zur Version legen (``wunschbilder/vorbild_m<nr>_<i>.png|jpg``, JPEG bleibt JPEG,
    alles andere wird PNG; große Bilder verkleinert). Fehlende oder unlesbare Dateien werden ausgelassen.
    Rückgabe: Pfade relativ zum Versionsordner. ``wunschbilder/`` bleibt auch in abgelegten Versionen beschreibbar."""
    vd = Path(version_dir)
    out: list[str] = []
    ziel_dir = vd / "wunschbilder"
    for q in quellen or []:
        q = Path(str(q)).expanduser()
        if not q.is_file():
            continue
        jpg = q.suffix.lower() in (".jpg", ".jpeg")
        i = len(out) + 1
        while True:
            name = f"vorbild_m{nr}_{i}{'.jpg' if jpg else '.png'}"
            if not (ziel_dir / name).exists():
                break
            i += 1
        ziel = ziel_dir / name
        try:
            ziel_dir.mkdir(parents=True, exist_ok=True)
            from PIL import Image
            with Image.open(q) as im:
                im.load()
                if max(im.size) > VORBILD_KANTE:
                    im.thumbnail((VORBILD_KANTE, VORBILD_KANTE))
                if jpg:
                    im.convert("RGB").save(ziel, quality=90)
                else:
                    (im if im.mode in ("RGB", "RGBA", "L", "LA", "P") else im.convert("RGBA")).save(ziel)
        except Exception:  # noqa: BLE001 – kein Bild (oder kein Pillow): auslassen
            try:
                ziel.unlink()
            except OSError:
                pass
            continue
        out.append(f"wunschbilder/{name}")
    return out


def markierung_erledigt(version_dir, nr: int, erledigt: bool = True, notiz: str = "") -> bool:
    liste = markierungen_lesen(version_dir)
    gefunden = False
    for m in liste:
        if m["nr"] == nr:
            m["erledigt"] = erledigt
            if notiz:
                m["notiz"] = notiz
            gefunden = True
    d.json_schreiben(Path(version_dir) / "markierungen.json", liste)
    return gefunden


def markierung_geprueft(version_dir, nr: int, geprueft: bool = True) -> bool:
    """Timo hat geprüft, dass der Wunsch umgesetzt ist (Prüfliste, UI13): ``geprueft`` und ``erledigt`` setzen bzw. beide
    zurücknehmen. Nur aus der Oberfläche – die KI meldet „umgesetzt“ über ``markierung_erledigt`` (mit Notiz)."""
    liste = markierungen_lesen(version_dir)
    gefunden = False
    for m in liste:
        if m["nr"] == nr:
            m["erledigt"] = bool(geprueft)
            if geprueft:
                m["geprueft"] = True
            else:
                m.pop("geprueft", None)
            gefunden = True
    if gefunden:
        d.json_schreiben(Path(version_dir) / "markierungen.json", liste)
    return gefunden


def markierung_loeschen(version_dir, nr: int) -> dict | None:
    """Entfernt eine Markierung (Wunsch) und gibt sie zurück – für „Rückgängig“. Nummern der anderen bleiben."""
    liste = markierungen_lesen(version_dir)
    weg = next((m for m in liste if m.get("nr") == nr), None)
    if weg is None:
        return None
    d.json_schreiben(Path(version_dir) / "markierungen.json", [m for m in liste if m.get("nr") != nr])
    return weg


def markierung_wiederherstellen(version_dir, eintrag: dict) -> bool:
    """Legt eine gelöschte Markierung mit ihrer alten Nummer wieder an (Rückgängig)."""
    liste = markierungen_lesen(version_dir)
    if any(m.get("nr") == eintrag.get("nr") for m in liste):
        return False
    liste.append(dict(eintrag))
    liste.sort(key=lambda m: m.get("nr", 0))
    d.json_schreiben(Path(version_dir) / "markierungen.json", liste)
    return True


def markierung_aendern(version_dir, nr: int, text: str | None = None, arten=None) -> bool:
    """Text und/oder Änderungsarten einer Markierung nachträglich ändern."""
    liste = markierungen_lesen(version_dir)
    gefunden = False
    for m in liste:
        if m.get("nr") == nr:
            if text is not None:
                m["text"] = text
            if arten is not None:
                if arten:
                    m["arten"] = [str(a) for a in arten]
                else:
                    m.pop("arten", None)
            gefunden = True
    if gefunden:
        d.json_schreiben(Path(version_dir) / "markierungen.json", liste)
    return gefunden


def _achsen(masse: list[float]) -> dict:
    x, y, z = masse
    return {"hoehe": y, "breite": x, "tiefe": z, "laenge": max(x, z)}


def _toleranz(*quellen) -> float:
    """Relative Maßtoleranz: erstes gültiges ``toleranz`` (Anteil 0.05 oder Prozent 5 bzw. „5 %“), sonst ±10 %."""
    for v in quellen:
        if isinstance(v, str):
            v = v.replace("%", "").replace(",", ".").strip()
        try:
            t = float(v)
        except (TypeError, ValueError):
            continue
        if t >= 1.0:                 # Prozentangabe
            t /= 100.0
        if 0.0 <= t < 1.0:
            return t
    return _TOL


def _passt(ist: float, soll: float, soll2, art: str, tol: float = _TOL) -> bool:
    if art == "hoechstens":
        return ist <= soll * (1 + tol)
    if art == "mindestens":
        return ist >= soll * (1 - tol)
    if art == "bereich" and soll2 is not None:
        lo, hi = sorted((soll, soll2))
        return lo * (1 - tol) <= ist <= hi * (1 + tol)
    return abs(ist - soll) <= soll * tol


def _auftrag(projekt_id, auftrag):
    if isinstance(auftrag, str):
        from core.dienste import auftraege
        return auftraege.lade(projekt_id, auftrag)
    return auftrag


def glb_plaetze(glb_pfad) -> dict[str, dict]:
    """Materialplätze, die das Modell selbst ausweist: ``materials[].extras.knetomati.platz``.
    Rückgabe {norm(platz): {"platz", "materialien": [Namen], "textur": bool}} (leer ohne GLB oder ohne Angaben)."""
    from core.dienste import glb_geometrie as gg
    from core.dienste import materialien
    try:
        j, _ = gg._chunks(Path(glb_pfad))
    except Exception:  # noqa: BLE001 – fehlendes/kaputtes GLB meldet ein anderer Punkt
        return {}
    out: dict[str, dict] = {}
    for m in j.get("materials") or []:
        kn = ((m.get("extras") or {}).get("knetomati") or {})
        platz = kn.get("platz") if isinstance(kn, dict) else None
        if not isinstance(platz, str) or not platz.strip():
            continue
        pbr = m.get("pbrMetallicRoughness") or {}
        e = out.setdefault(materialien.norm(platz), {"platz": platz.strip(), "materialien": [], "textur": False})
        e["materialien"].append(m.get("name") or "")
        e["textur"] = e["textur"] or "baseColorTexture" in pbr
    return out


def _punkt_materialplaetze(auftrag: dict | None, man: dict, vd: Path | None = None) -> dict | None:
    """Prüfpunkt „Materialplätze“: angeforderte Plätze gegen `materialzuordnung.nicht_gefunden` und Warnungen.
    Leere Team-/Fraktionsplätze (umfärbbar) sind in Ordnung, sie bekommen nur einen Hinweis.
    Plätze, die das Modell selbst über ``extras.knetomati.platz`` am Material ausweist, gelten als zugeordnet
    (Hinweis, wenn ein solches Material keine Farbtextur hat)."""
    from core.dienste import materialien
    mz = man.get("materialzuordnung") or {}
    im_glb = glb_plaetze(vd / "modell.glb") if vd is not None and (vd / "modell.glb").is_file() else {}
    verlangt = materialien.plaetze_aus_auftrag(auftrag or {}) or list(mz.get("plaetze") or []) \
        or [e["platz"] for e in im_glb.values()]
    if not verlangt:
        return None   # nichts verlangt: Punkt entfällt
    n = materialien.norm
    ohne_tex = [im_glb[n(p)]["platz"] for p in verlangt if n(p) in im_glb and not im_glb[n(p)]["textur"]]
    tex_hinweis = ["ohne Farbtextur: " + ", ".join(ohne_tex)] if ohne_tex else []
    if im_glb and not mz:
        fehlt_glb = [p for p in verlangt if n(p) not in im_glb]
        teile = [f"alle {len(verlangt)} Plätze im Modell ausgewiesen (extras.knetomati.platz)" if not fehlt_glb
                 else "nicht gefunden: " + ", ".join(fehlt_glb)]
        return {"punkt": "Materialplätze", "ok": not fehlt_glb, "text": "; ".join(teile + tex_hinweis)}
    if not mz:
        return {"punkt": "Materialplätze", "ok": False,
                "text": "verlangt: " + ", ".join(verlangt) + " – noch keinem Material zugeordnet"}
    if mz.get("fehler"):
        return {"punkt": "Materialplätze", "ok": False, "text": " ".join(mz.get("warnungen") or ["Zuordnung fehlgeschlagen"])}
    vorhanden = {n(p) for p in mz.get("plaetze") or []} | set(im_glb)
    leer = {n(p) for p in mz.get("nicht_gefunden") or []} - set(im_glb)
    umf = {n(p) for p in (mz.get("umfaerbbar") or {})}
    fehlt = [p for p in verlangt if n(p) not in vorhanden or (n(p) in leer and n(p) not in umf)]
    nur_hinweis = [p for p in verlangt if n(p) in leer and n(p) in umf and n(p) in vorhanden]
    teile = []
    if fehlt:
        teile.append("nicht gefunden: " + ", ".join(fehlt))
    else:
        teile.append(f"alle {len(verlangt)} Plätze vorhanden")
    if nur_hinweis:
        teile.append("leer, aber umfärbbar: " + ", ".join(nur_hinweis))
    if mz.get("warnungen"):
        teile.append(f"{len(mz['warnungen'])} Warnung(en): " + " | ".join(mz["warnungen"][:3]))
    teile += tex_hinweis
    return {"punkt": "Materialplätze", "ok": not fehlt, "text": "; ".join(teile)}


def pruefliste(projekt_id: str, auftrag_or_None, version_dir) -> list[dict]:
    vd = Path(version_dir)
    auftrag = _auftrag(projekt_id, auftrag_or_None)
    out = []
    glb_pfad = vd / "modell.glb"
    vorhanden = glb_pfad.is_file()
    out.append({"punkt": "GLB vorhanden", "ok": vorhanden,
                "text": "modell.glb gefunden" if vorhanden else "modell.glb fehlt"})
    try:
        man = manifest_lesen(vd)
    except FileNotFoundError:
        man = {}
    gi = None
    if vorhanden:
        try:
            gi = glb.info(glb_pfad)
        except Exception as e:  # noqa: BLE001
            out.append({"punkt": "GLB lesbar", "ok": False, "text": f"GLB nicht lesbar: {e}"})

    # Budget
    bereich = vd.parent.parent.parent.name if vd.parent.name == "versionen" else None
    budget = auftrag.get("max_dreiecke") if auftrag else None
    if not budget and bereich:
        try:
            budget = projekte.budget(projekt_id, bereich)
        except FileNotFoundError:
            budget = None
    dreiecke = gi["dreiecke"] if gi else man.get("dreiecke")
    if budget and dreiecke is not None:
        ok = dreiecke <= budget
        out.append({"punkt": "Dreiecke im Budget", "ok": ok, "text": f"{dreiecke} von höchstens {budget}"})
    elif dreiecke is not None:
        out.append({"punkt": "Dreiecke im Budget", "ok": None, "text": f"{dreiecke} Dreiecke, kein Budget festgelegt"})
    else:
        out.append({"punkt": "Dreiecke im Budget", "ok": None, "text": "Dreiecke unbekannt"})

    # Maße
    masse = gi["masse"] if gi else man.get("masse_m")
    forderungen = (auftrag or {}).get("masse") or []
    if forderungen and masse:
        ist = _achsen(masse)
        for f in forderungen:
            fak = _FAKTOR.get(f.get("einheit", "m"), 1.0)
            soll, soll2 = f["wert"] * fak, (f["wert2"] * fak if f.get("wert2") is not None else None)
            art = f.get("art", "genau")
            tol = _toleranz(f.get("toleranz"), (auftrag or {}).get("mass_toleranz"), (auftrag or {}).get("toleranz"))
            tt = f"±{tol * 100:g} %"
            if f["was"] == "grundriss":
                a, b = sorted((ist["breite"], ist["tiefe"]), reverse=True)
                s = sorted((soll, soll2 if soll2 is not None else soll), reverse=True)
                ok = _passt(a, s[0], None, art, tol) and _passt(b, s[1], None, art, tol)
                txt = f"Grundriss {a:.3f} × {b:.3f} m, verlangt {s[0]:.3f} × {s[1]:.3f} m ({tt})"
            elif f["was"] in ist:
                ok = _passt(ist[f["was"]], soll, soll2, art, tol)
                txt = f"{f['was']} {ist[f['was']]:.3f} m, verlangt {soll:.3f} m ({art}, {tt})"
            else:
                out.append({"punkt": f"Maß {f['was']}", "ok": None, "text": "unbekannte Maßangabe"})
                continue
            out.append({"punkt": f"Maß {f['was']}", "ok": ok, "text": txt})
    elif forderungen:
        out.append({"punkt": "Maße laut Auftrag", "ok": None, "text": "Maße des Modells unbekannt"})
    else:
        out.append({"punkt": "Maße laut Auftrag", "ok": None, "text": "keine Maße im Auftrag"})

    # Einzelne Achsen angepasst (höchstens 10 % vom gleichmäßigen Faktor) oder Soll nicht erreichbar
    anp = man.get("massanpassung") or {}
    if anp.get("verzerrt"):
        out.append({"punkt": "Maße verzerrt", "ok": False,
                    "text": "Die genauen Maße waren nur mit starker Verzerrung zu erreichen. Es wurde höchstens um 10 % "
                            "angepasst: " + " ".join(anp.get("hinweise") or [])})
    elif anp.get("einzeln"):
        f = anp.get("achsenfaktoren") or []
        out.append({"punkt": "Achsen einzeln angepasst", "ok": True,
                    "text": "Breite, Höhe und Tiefe wurden einzeln skaliert (höchstens 10 % Abweichung vom "
                            "gleichmäßigen Faktor)" + (f": {' / '.join(f'{v:.3f}' for v in f)}" if f else "")})

    punkt_mat = _punkt_materialplaetze(auftrag, man, vd)
    if punkt_mat:
        out.append(punkt_mat)

    # Baugruppe: alle Teile als Knoten da, Namen eindeutig, bewegliche Teile mit Drehpunkt (nur wenn Teile im Manifest)
    if man.get("teile"):
        if vorhanden:
            try:
                from core.dienste import baugruppen
                r = baugruppen.teile_pruefen(glb_pfad, man["teile"])
                out.append({"punkt": "Teile", "ok": r["ok"], "text": r["text"]})
            except Exception as e:  # noqa: BLE001
                out.append({"punkt": "Teile", "ok": False, "text": f"Teile nicht prüfbar: {e}"})
        else:
            out.append({"punkt": "Teile", "ok": False, "text": "modell.glb fehlt"})

    # Schadenszustände (intakt/platt/zerbrochen … als Knoten, beilagen/zustaende.json): nur wenn das Modell welche hat
    try:
        from core.dienste import schaden
        out += schaden.pruefpunkte(vd, budget)
    except Exception as e:  # noqa: BLE001
        out.append({"punkt": "Zustände", "ok": False, "text": f"Schadenszustände nicht prüfbar: {e}"})
    # Zustände nach vorhandenen Kennzeichen (extras damage_only/build_only/phase_*/state_only, Knoten „Destroyed“ …):
    # Budget und Hülle je sichtbarem Zustand; je Zustand eigenes Budget über auftrag.max_dreiecke_zustaende
    try:
        from core.dienste import kennzeichen
        out += kennzeichen.pruefpunkte(vd, budget, (auftrag or {}).get("max_dreiecke_zustaende"))
    except Exception as e:  # noqa: BLE001
        out.append({"punkt": "Zustände", "ok": False, "text": f"Kennzeichen-Zustände nicht prüfbar: {e}"})
    # Grundriss-Beilage (Gebäude, beilagen/grundriss.json): nur wenn die Version eine hat
    try:
        from core.dienste import grundriss
        out += grundriss.pruefpunkte(vd)
    except Exception as e:  # noqa: BLE001
        out.append({"punkt": "Grundriss", "ok": False, "text": f"Grundriss nicht prüfbar: {e}"})
    # AU5: Ton-Beilage (beilagen/ton.json): Format, Clips/Zustände/Zeitpunkte gegen das Modell, Töne abgenommen – nur wenn da
    try:
        from core.dienste import ton_clip
        out += ton_clip.pruefpunkte(projekt_id, vd)
    except Exception as e:  # noqa: BLE001
        out.append({"punkt": "Ton-Beilage", "ok": False, "text": f"Ton-Beilage nicht prüfbar: {e}"})

    # VS1: abgelegte Version noch vollständig? (leer trotz Manifest, Dateien fehlen oder geändert) – nur bei Befund
    try:
        punkt_vs = versionsschutz.pruefpunkt(vd)
    except Exception as e:  # noqa: BLE001
        punkt_vs = {"punkt": "Version vollständig", "ok": None, "text": f"nicht prüfbar: {e}"}
    if punkt_vs:
        out.append(punkt_vs)

    # WB1: Bauplan (erzeuger/) – Hinweis „Bauplan fehlt“ bei Skript-Versionen, Fehler bei geänderten Kopien
    try:
        from core.dienste import bauplan
        punkt_bp = bauplan.pruefpunkt(vd, man)
    except Exception as e:  # noqa: BLE001
        punkt_bp = {"punkt": "Bauplan", "ok": None, "text": f"nicht prüfbar: {e}"}
    if punkt_bp:
        out.append(punkt_bp)

    # AE1: Änderungsbericht – jeder Wunsch zur Vorversion braucht einen Status (nur wenn es Wünsche oder einen Bericht gibt)
    try:
        from core.dienste import aenderungen
        punkt_ae = aenderungen.pruefpunkt(vd)
    except Exception as e:  # noqa: BLE001
        punkt_ae = {"punkt": "Änderungsbericht", "ok": None, "text": f"nicht prüfbar: {e}"}
    if punkt_ae:
        out.append(punkt_ae)

    # Lizenz (weist nur hin, sperrt nie etwas)
    from core.dienste import lizenzen
    try:
        md = Path(version_dir).parent.parent
    except Exception:
        md = None
    z = lizenzen.zusammenfassung(man.get("lizenz"), md)
    urh = (man.get("lizenz") or {}).get("urheber")
    out.append({"punkt": "Lizenz gesetzt", "ok": lizenzen.ampel(z["stufe"]), "stufe": z["stufe"], "lizenz": z["kurz"],
                "text": f"Lizenz: {z['kurz']}. {z['text']}" + (f" Urheber: {urh}." if urh else "")})
    return out
