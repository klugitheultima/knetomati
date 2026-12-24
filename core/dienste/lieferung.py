"""Lieferung: abgenommene Versionen eingefroren bereitstellen."""
from __future__ import annotations

import shutil
from pathlib import Path

from core.dienste import _datei as d
from core.dienste import auftraege, lizenzen, projekte, versionen


OFFEN_BEI_LIEFERUNG = ("abnahme", "zurueck", "freigegeben")


def bereitstellen(projekt_id: str, bereich_id: str, modell_id: str, n: int) -> Path:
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
        if a.get("modell") == modell_id and a.get("bereich", bereich_id) in (bereich_id, "") \
                and a.get("status") in OFFEN_BEI_LIEFERUNG:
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
    return ziel


def zuruecknehmen(projekt_id: str, bereich_id: str, modell_id: str, n: int) -> None:
    """Macht eine Abnahme rückgängig: Version wieder „abnahme“, Lieferpaket weg, Auftrag wieder „abnahme“."""
    vd = projekte.version_pfad(projekt_id, bereich_id, modell_id, n)
    versionen.manifest_aendern(vd, status="abnahme")
    ziel = projekte.projekt_pfad(projekt_id) / "lieferungen" / f"{modell_id}_v{int(n)}"
    if ziel.exists():
        shutil.rmtree(ziel)
    projekte.modell_speichern(projekt_id, bereich_id, modell_id, {"status": "abnahme"})
    for a in reversed(auftraege.liste(projekt_id)):
        if a.get("modell") == modell_id and a.get("status") == "bereitgestellt":
            auftraege.status_setzen(projekt_id, a["id"], "abnahme", "Abnahme zurückgenommen")
            break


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
