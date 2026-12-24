"""Gemeinsame Logik zum Einreihen von „Kneten“-Aufträgen (Werkstatt und 3D-Ansicht)."""

from __future__ import annotations

from pathlib import Path

from app import kern, protokoll


def bilder_des_modells(kontext) -> list[Path]:
    md = kontext.modell_dir()
    if md is None:
        return []
    q = md / "quellen"
    if not q.is_dir():
        return []
    return [p for p in sorted(q.iterdir()) if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp")]


def masse_des_modells(kontext) -> tuple[list[dict], str]:
    """Maße und Auftrags-ID aus dem neuesten offenen Auftrag dieses Modells (sonst aus modell.json)."""
    masse, auftrag = [], ""
    if kontext.projekt:
        for a in reversed(kern.wert("auftraege.liste", kontext.projekt, standard=[])):
            if a.get("modell") == kontext.modell and a.get("status") not in ("verworfen", "bereitgestellt", "zusammengefuehrt"):
                masse, auftrag = a.get("masse", []), a.get("id", "")
                break
    if not masse and kontext.modell:
        masse = kern.wert("projekte.modell_lade", kontext.projekt, kontext.bereich, kontext.modell,
                          standard={}).get("masse", []) or []
        masse = [m for m in masse if isinstance(m, dict)]
    return masse, auftrag


def einreihen(kontext, bild: Path, aufloesung=1024, max_dreiecke=None, varianten=1, beschreibung="",
              seed=42, extra: dict | None = None) -> tuple[bool, str]:
    """Reiht n Kneten-Jobs ein. Rückgabe (ok, Meldung).
    ``extra``: weitere Job-Daten (z. B. teile, materialplaetze, basis_version, nachbessern_arten beim Nachbessern)."""
    ws = kontext.warteschlange
    if ws is None:
        return False, "Die Warteschlange ist noch nicht verfügbar (Kern-Baustein fehlt)."
    if not (kontext.projekt and kontext.bereich and kontext.modell):
        return False, "Bitte zuerst ein Modell im Projektbaum wählen."
    masse, auftrag = masse_des_modells(kontext)
    daten = {"projekt": kontext.projekt, "bereich": kontext.bereich, "modell": kontext.modell,
             "bild": str(bild), "aufloesung": int(aufloesung), "max_dreiecke": max_dreiecke, "masse": masse,
             "seed": seed}
    if auftrag:
        daten["auftrag"] = auftrag
    if beschreibung:
        daten["beschreibung"] = beschreibung
    if extra:
        daten.update({k: v for k, v in extra.items() if v is not None})
    ids = []
    try:
        for i in range(max(1, int(varianten))):
            d = dict(daten, seed=seed + i)
            ids.append(ws.einreihen("kneten", d))
    except Exception as e:  # noqa: BLE001
        return False, f"Konnte nicht einreihen: {e}"
    protokoll.log(f"Kneten eingereiht: {ids}")
    kontext.aktualisieren()
    return True, f"{len(ids)} Auftrag/Aufträge in die Warteschlange gelegt."
