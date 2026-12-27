"""Schnellstart und automatische Abholung: Bild + Anweisung -> Projekt/Modell/Auftrag/Job, ohne Pflichtdialog."""

from __future__ import annotations

import json
from pathlib import Path

from app import kern, protokoll

SCHNELL_PROJEKT = "Schnelltests"
SCHNELL_BEREICH = "Allgemein"
BILD_ENDUNGEN = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def projekt_fuer_schnellstart(kontext) -> tuple[bool, str]:
    """Aktives Projekt, sonst „Schnelltests“ (wird bei Bedarf angelegt)."""
    if kontext.projekt:
        return True, kontext.projekt
    for p in kern.wert("projekte.liste", standard=[]):
        if p["name"] == SCHNELL_PROJEKT:
            return True, p["id"]
    ok, p = kern.rufe("projekte.anlegen", SCHNELL_PROJEKT, "dateien")
    return (True, p["id"]) if ok else (False, str(p))


def _auftrag_selbst(kontext, bild: Path, anweisung: str) -> dict:
    """Eigener Ersatz, falls core.dienste.schnell fehlt."""
    ok, pid = projekt_fuer_schnellstart(kontext)
    if not ok:
        raise RuntimeError(f"Projekt konnte nicht angelegt werden: {pid}")
    bid = kern.rufe("projekte.bereich_anlegen", pid, SCHNELL_BEREICH)[1]
    ok, mid = kern.rufe("projekte.modell_anlegen", pid, bid, bild.stem)
    if not ok:
        raise RuntimeError(str(mid))
    ok, e = kern.rufe("import_dateien.importieren", pid, bid, mid, str(bild), "ki_eingabe", None, "eigen", "eigen")
    if not ok:
        raise RuntimeError(f"Bild konnte nicht übernommen werden: {e}")
    ok, a = kern.rufe("auftraege.anlegen", pid, {"titel": bild.stem, "projekt": pid, "bereich": bid, "modell": mid,
                                                 "weg": "ki", "beschreibung": anweisung, "masse": [],
                                                 "max_dreiecke": None})
    if not ok:
        raise RuntimeError(f"Auftrag konnte nicht angelegt werden: {a}")
    kern.rufe("auftraege.status_setzen", pid, a["id"], "freigegeben", "Schnellstart")
    return {"projekt": pid, "bereich": bid, "modell": mid, "auftrag": a["id"]}


def schnellkneten(kontext, bild: Path, anweisung: str, aufloesung=1024) -> tuple[bool, str, dict]:
    """Bild + Anweisung -> freigegebener Auftrag (core.dienste.schnell) -> sofort abholen und einreihen.

    Rückgabe (ok, Meldung, info{projekt,bereich,modell,auftrag}).
    """
    bild = Path(bild)
    if not bild.is_file():
        return False, "Das Bild wurde nicht gefunden.", {}
    if kontext.warteschlange is None:
        return False, "Die Warteschlange ist nicht verfügbar – der Kern-Baustein fehlt.", {}
    schnell = kern.modul("schnell")
    try:
        if schnell is not None and hasattr(schnell, "schnell_auftrag"):
            info = schnell.schnell_auftrag(bild, anweisung)
        else:
            info = _auftrag_selbst(kontext, bild, anweisung)
    except Exception as e:  # noqa: BLE001
        return False, f"Auftrag konnte nicht angelegt werden: {e}", {}
    kontext.schnell_modelle.add((info["projekt"], info["modell"]))
    kontext.setze_projekt(info["projekt"])
    kontext.aktualisieren()
    kontext.waehle(info["bereich"], info["modell"], None)
    abgeholt = abholen(kontext, aufloesung=aufloesung)
    if info["auftrag"] not in abgeholt:
        return False, "Der Auftrag liegt bereit, konnte aber nicht gestartet werden.", info
    protokoll.log(f"Schnellstart: {info['projekt']}/{info['bereich']}/{info['modell']}")
    return True, "Wird geknetet …", info


# ---------------------------------------------------------------------------
def _bild_fuer_auftrag(pid: str, a: dict) -> Path | None:
    if a.get("bereich") and a.get("modell"):
        ok, md = kern.rufe("projekte.modell_pfad", pid, a["bereich"], a["modell"])
        if ok and (Path(md) / "quellen").is_dir():
            q = Path(md) / "quellen"
            # zuerst die in der Werkstatt gewählte Eingabe (z. B. freigestellt), dann die letzte KI-Eingabe
            mj = kern.wert("projekte.modell_lade", pid, a["bereich"], a["modell"], standard={}) or {}
            if mj.get("eingabe") and (q / mj["eingabe"]).is_file():
                return q / mj["eingabe"]
            try:
                eintraege = json.loads((q / "quellen.json").read_text(encoding="utf-8"))
            except Exception:
                eintraege = []
            for e in reversed(eintraege if isinstance(eintraege, list) else []):
                if e.get("art") == "ki_eingabe" and (q / str(e.get("datei", ""))).is_file():
                    return q / e["datei"]
            for p in sorted(q.iterdir()):
                if p.suffix.lower() in BILD_ENDUNGEN:
                    return p
    pd = kern.projekt_dir(pid)
    if pd is not None:
        for ad in sorted((pd / "auftraege").glob(f"*_{a['id']}")):
            an = ad / "anhaenge"
            if an.is_dir():
                for p in sorted(an.iterdir()):
                    if p.suffix.lower() in BILD_ENDUNGEN:
                        return p
    return None


def abholen(kontext, aufloesung=1024) -> list[str]:
    """Prüft alle Projekte: freigegebene KI-Aufträge mit Bild werden eingereiht. Rückgabe: Auftrags-IDs."""
    ws = kontext.warteschlange
    if ws is None:
        return []
    erledigt = []
    for p in kern.wert("projekte.liste", standard=[]):
        pid = p["id"]
        for a in kern.wert("auftraege.liste", pid, "freigegeben", standard=[]):
            if a.get("weg") != "ki" or a.get("status") != "freigegeben" or a.get("geparkt"):   # PK1: geparkt
                continue
            bild = _bild_fuer_auftrag(pid, a)
            if bild is None:
                continue
            bid, mid = a.get("bereich") or SCHNELL_BEREICH, a.get("modell")
            ok, _ = kern.rufe("projekte.bereich_anlegen", pid, bid)
            if not mid or not kern.rufe("projekte.modell_pfad", pid, bid, mid)[0]:
                ok, mid = kern.rufe("projekte.modell_anlegen", pid, bid, a.get("titel") or "Modell")
                if not ok:
                    continue
                kern.rufe("auftraege.aendern", pid, a["id"], bereich=bid, modell=mid)
            md = kern.wert("projekte.modell_pfad", pid, bid, mid)
            if bild.parent.name == "anhaenge" and md:   # Bild als Eingabe in das Modell übernehmen
                ok, e = kern.rufe("import_dateien.importieren", pid, bid, mid, str(bild), "ki_eingabe", None, "eigen", "eigen")
                if ok:
                    bild = Path(md) / "quellen" / e["datei"]
            # Einstellungen des Modells (z. B. per MCP freigegeben) gelten vor dem Standard der Oberfläche
            einst = kern.wert("projekte.modell_lade", pid, bid, mid, standard={}) or {}
            einst = einst.get("einstellungen") or {}
            daten = {"projekt": pid, "bereich": bid, "modell": mid, "bild": str(bild),
                     "aufloesung": int(einst.get("aufloesung") or aufloesung),
                     "max_dreiecke": einst.get("max_dreiecke") or a.get("max_dreiecke"),
                     "masse": a.get("masse", []), "seed": 42, "auftrag": a["id"],
                     "beschreibung": a.get("beschreibung", ""), "anweisung": a.get("beschreibung", "")}
            try:
                ws.einreihen("kneten", daten)
            except Exception as e:  # noqa: BLE001
                protokoll.log(f"Abholen fehlgeschlagen: {e}")
                continue
            kern.rufe("auftraege.status_setzen", pid, a["id"], "in_arbeit", "automatisch abgeholt")
            protokoll.log(f"Auftrag {pid}/{a['id']} automatisch abgeholt")
            erledigt.append(a["id"])
    if erledigt:
        kontext.aktualisieren()
    return erledigt
