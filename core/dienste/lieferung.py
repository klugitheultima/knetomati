"""Lieferung: abgenommene Versionen eingefroren bereitstellen."""
from __future__ import annotations

import shutil
from pathlib import Path

from core.dienste import _datei as d
from core.dienste import auftraege, lizenzen, projekte, versionen


OFFEN_BEI_LIEFERUNG = ("abnahme", "zurueck", "freigegeben", "in_arbeit")


def bereitstellen(projekt_id: str, bereich_id: str, modell_id: str, n: int, paket: bool = True) -> Path:
    """Lieferung anlegen. ``paket=False``: das ZIP daneben baut der Aufrufer selbst (``pakete.nach_bereitstellen``),
    z. B. die Oberfläche im Hintergrund (AB1), damit „Passt so“ nicht auf die Kompression wartet."""
    vd = projekte.version_pfad(projekt_id, bereich_id, modell_id, n)
    man = versionen.manifest_lesen(vd)
    if man.get("status") != "abgenommen":
        raise PermissionError(f"Version nicht abgenommen (Status: {man.get('status')})")
    ziel = projekte.projekt_pfad(projekt_id) / "lieferungen" / f"{modell_id}_v{int(n)}"
    if ziel.exists():
        shutil.rmtree(ziel)
    ziel.mkdir(parents=True)
    zeilen = []
    # Detailstufen und Varianten (modell_lod1.glb, modell_jung.glb …) gehören mit in die Lieferung,
    # Arbeitsdateien wie KI-Rohformen nicht.
    stufen = sorted(p.name for p in vd.glob("modell_*.glb") if p.is_file())
    for name in ("modell.glb", *stufen, "manifest.json", "bericht.md"):
        if (vd / name).is_file():
            d.kopieren(vd / name, ziel / name)
            zeilen.append(f"{d.sha256_datei(ziel / name)}  {name}")
    # vorschau/ und beilagen/ (z. B. Clip-Zeiten für den Einbau) gehen vollständig mit.
    for unter in ("vorschau", "beilagen"):
        if (vd / unter).is_dir():
            for p in sorted((vd / unter).iterdir()):
                if p.is_file():
                    d.kopieren(p, ziel / unter / p.name)
                    zeilen.append(f"{d.sha256_datei(ziel / unter / p.name)}  {unter}/{p.name}")
    d.schreiben(ziel / "pruefsummen.sha256", "\n".join(zeilen) + "\n")
    projekte.modell_speichern(projekt_id, bereich_id, modell_id, {"status": "bereitgestellt"})
    for a in auftraege.liste(projekt_id):
        # Offene Aufträge des Modells mit abschließen – auch „zurueck“/„freigegeben“: Wer bereitstellt, ist fertig.
        # Ausnahme: ein freigegebener Folgeauftrag, der erst NACH dieser Version angelegt wurde (z. B. „v3 mit …“) –
        # den kann diese Version nicht erfüllen; er bleibt offen. Ebenso „in Arbeit“, wenn die Arbeit erst NACH dieser
        # Version begann (läuft gerade eine Nachbesserung). Begann sie davor, ist diese Version ihr Ergebnis – der Worker
        # hat nur vergessen, „abnahme“ zu melden (27.12.: Auftrag blieb nach Abnahme und Lieferung auf „in Arbeit“).
        if a.get("modell") == modell_id and a.get("bereich", bereich_id) in (bereich_id, "") \
                and a.get("status") in OFFEN_BEI_LIEFERUNG and not _folgeauftrag(a, man):
            auftraege.status_setzen(projekt_id, a["id"], "bereitgestellt", f"Lieferung {ziel.name}")
    credits = projekte.projekt_pfad(projekt_id) / "CREDITS.md"
    lic = man.get("lizenz") or {}
    z = lizenzen.zusammenfassung(lic, projekte.modell_pfad(projekt_id, bereich_id, modell_id))
    zusatz = f"- {modell_id} v{n}: Lizenz {z['eintraege'][0]['art']} ({z['eintraege'][0]['kurz']})\n"
    if lic.get("urheber"):
        zusatz += f"  - Urheber: {lic['urheber']}\n"
    if lic.get("quelle_url"):
        zusatz += f"  - Quelle: {lic['quelle_url']}\n"
    for h in lic.get("hinweise") or []:
        zusatz += f"  - Hinweis: {h}\n"
    for q in lizenzen.aus_quellen(projekte.modell_pfad(projekt_id, bereich_id, modell_id)):
        zusatz += (f"  - Quelldatei {q['datei']}: {q['art']}" + (f", Urheber {q['urheber']}" if q["urheber"] else "")
                   + (f", Quelle {q['quelle_url']}" if q["quelle_url"] else "") + "\n")
    if z["stufe"] != "ok":
        zusatz += "  - ACHTUNG, bitte beachten:\n" + "\n".join(
            f"    - {i['text']}" for i in z["eintraege"] if i["stufe"] != "ok") + "\n"
    alt = credits.read_text(encoding="utf-8") if credits.is_file() else "# Credits\n\n"
    if zusatz not in alt:
        d.schreiben(credits, alt + zusatz)
    if paket:
        from core.dienste import pakete       # PK1: ZIP-Paket daneben (Einstellung, Standard an); wirft nie
        pakete.nach_bereitstellen(projekt_id, modell_id, n)
    return ziel


def _folgeauftrag(a: dict, man: dict) -> bool:
    """Gehört der Auftrag zu späterer Arbeit als diese Version? Freigegeben: jünger als die Version (Erstellzeit).
    In Arbeit: der letzte Wechsel auf „in Arbeit“ liegt nach der Erstellzeit der Version."""
    if not man.get("erstellt"):
        return False
    version_t = auftraege._alter({"erstellt": man["erstellt"]})[0]
    if a.get("status") == "freigegeben":
        return auftraege._alter(a)[0] > version_t
    if a.get("status") == "in_arbeit":
        start = next((v.get("zeit") for v in reversed(a.get("verlauf") or []) if v.get("status") == "in_arbeit"), None)
        return auftraege._alter({"erstellt": start or a.get("erstellt") or ""})[0] > version_t
    return False


def _gelieferter_auftrag(projekt_id: str, bereich_id: str, modell_id: str, n: int) -> dict | None:
    """Der Auftrag, der mit dieser Lieferung abgeschlossen wurde: bevorzugt der, dessen Verlauf „Lieferung <modell>_v<n>“
    nennt, sonst der zuletzt bereitgestellte des Modells."""
    name = f"Lieferung {modell_id}_v{int(n)}"
    bereit = [a for a in auftraege.des_modells(projekt_id, bereich_id, modell_id) if a.get("status") == "bereitgestellt"]
    for a in reversed(bereit):
        if (a.get("verlauf") or [{}])[-1].get("notiz") == name:
            return a
    return bereit[-1] if bereit else None


def zuruecknehmen(projekt_id: str, bereich_id: str, modell_id: str, n: int) -> dict:
    """Macht eine Abnahme rückgängig: Version wieder „abnahme“, Lieferpaket weg, Modell wieder „abnahme“.

    Der mitgelieferte Auftrag geht wieder auf „abnahme“ – AUSSER es gibt für das Modell schon einen neueren offenen
    Auftrag (z. B. einen Folgewunsch „v3 mit …“). Dann wird der alte nicht wiederbelebt, sondern in den neueren
    zusammengeführt (Status „zusammengefuehrt“, Verlaufsnotiz in beiden), damit pro Modell nur EIN offener Auftrag
    führend ist und nichts „wartet auf dich“ meldet, was im neueren Auftrag weitergeht.

    Rückgabe {"auftrag": ID|None, "zusammengefuehrt_in": ID|None}."""
    vd = projekte.version_pfad(projekt_id, bereich_id, modell_id, n)
    versionen.manifest_aendern(vd, status="abnahme")
    ziel = projekte.projekt_pfad(projekt_id) / "lieferungen" / f"{modell_id}_v{int(n)}"
    if ziel.exists():
        shutil.rmtree(ziel)
    from core.dienste import pakete       # PK1: das ZIP-Paket der Lieferung verschwindet mit
    pakete.entfernen(projekt_id, modell_id, n)
    projekte.modell_speichern(projekt_id, bereich_id, modell_id, {"status": "abnahme"})
    a = _gelieferter_auftrag(projekt_id, bereich_id, modell_id, n)
    if a is None:
        return {"auftrag": None, "zusammengefuehrt_in": None}
    neuere = [b for b in auftraege.des_modells(projekt_id, bereich_id, modell_id)
              if b["id"] != a["id"] and b.get("status") in auftraege.OFFEN and auftraege._alter(b) > auftraege._alter(a)]
    if not neuere:
        auftraege.status_setzen(projekt_id, a["id"], "abnahme", "Abnahme zurückgenommen")
        return {"auftrag": a["id"], "zusammengefuehrt_in": None}
    b = neuere[-1]
    auftraege.zusammenfuehren(
        projekt_id, a["id"], b["id"],
        f"Abnahme von v{int(n)} zurückgenommen – weiter in Auftrag {b.get('titel', b['id'])}",
        f"Abnahme von v{int(n)} zurückgenommen: Der frühere Auftrag „{a.get('titel', a['id'])}“ ({a['id']}) "
        f"ist hier zusammengeführt – v{int(n)} wartet wieder auf Timos Urteil, Wünsche dazu gehören in diesen Auftrag.")
    return {"auftrag": a["id"], "zusammengefuehrt_in": b["id"]}


def liste(projekt_id: str) -> list[dict]:
    wurzel = projekte.projekt_pfad(projekt_id) / "lieferungen"
    out = []
    if wurzel.is_dir():
        for p in sorted(wurzel.iterdir()):
            if p.is_dir() and "_v" in p.name:
                modell, _, n = p.name.rpartition("_v")
                g = p / "modell.glb"
                out.append({"name": p.name, "modell": modell, "version": int(n) if n.isdigit() else None,
                            "pfad": str(p), "groesse": g.stat().st_size if g.is_file() else 0})
    return out
