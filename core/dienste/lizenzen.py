"""Lizenz-Kunde: was bedeutet welche Lizenz? Sie sperrt nie etwas, sie weist nur deutlich hin.

Stufen: ``ok`` (nichts zu beachten), ``hinweis`` (etwas beachten), ``warnung`` (wichtig, vor allem für Spiele).
"""
from __future__ import annotations

from pathlib import Path

from core.dienste import _datei as d

DINO = "DINOv3/Meta (Erzeugung)"
# Reihenfolge = Auswahl im Import-Dialog
PROJEKT = "von Projekt geliefert"
ARTEN = ["eigen", PROJEKT, "CC0", "CC-BY", "CC-BY-SA", "CC-BY-NC", "CC-BY-ND", "CC-BY-NC-SA", "CC-BY-NC-ND", DINO, "unklar"]

_NAMENSNENNUNG = "Namensnennung nötig: Urheber, Quelle und Lizenz kommen in die CREDITS.md."
_SA = "Abgeleitete Werke müssen unter derselben Lizenz weitergegeben werden."
_NC = "NICHT für kommerzielle Spiele erlaubt."
_ND = "Keine Veränderung erlaubt – Kneten, Skalieren und Anpassen ist eine Veränderung!"

_INFO = {
    "eigen": ("ok", "Eigenes Werk", "Eigenes Werk – keine Einschränkung."),
    PROJEKT: ("hinweis", "Vom Projekt geliefert", "Vom Projekt geliefert (Referenz des Auftraggebers) – die Rechte liegen "
              "beim Projekt, Nutzung nur für dieses Projekt."),
    "CC0": ("ok", "CC0 – frei", "CC0: frei nutzbar, keine Pflichten."),
    "CC-BY": ("hinweis", "CC-BY – Namensnennung", "CC-BY: " + _NAMENSNENNUNG),
    "CC-BY-SA": ("hinweis", "CC-BY-SA – Namensnennung + gleiche Lizenz",
                 "CC-BY-SA: " + _NAMENSNENNUNG + " " + _SA),
    "CC-BY-NC": ("warnung", "CC-BY-NC – nicht kommerziell",
                 "CC-BY-NC: " + _NC + " " + _NAMENSNENNUNG),
    "CC-BY-ND": ("warnung", "CC-BY-ND – keine Veränderung",
                 "CC-BY-ND: " + _ND + " " + _NAMENSNENNUNG),
    "CC-BY-NC-SA": ("warnung", "CC-BY-NC-SA – nicht kommerziell",
                    "CC-BY-NC-SA: " + _NC + " " + _SA + " " + _NAMENSNENNUNG),
    "CC-BY-NC-ND": ("warnung", "CC-BY-NC-ND – nicht kommerziell, keine Veränderung",
                    "CC-BY-NC-ND: " + _NC + " " + _ND + " " + _NAMENSNENNUNG),
    DINO: ("hinweis", "Erzeugt mit DINOv3 (Meta)",
           "Bei der Erzeugung kam ein Modell unter der DINOv3-Lizenz (Meta) zum Einsatz. Bitte deren Bedingungen "
           "beachten und in den Credits erwähnen."),
    "unklar": ("warnung", "Lizenz unklar", "Die Lizenz ist unklar – bitte klären, bevor das Modell in einem Spiel landet."),
}
_RANG = {"ok": 0, "hinweis": 1, "warnung": 2}
_ALIAS = {"cc-by": "CC-BY", "cc0": "CC0", "eigen": "eigen", "unbekannt": "unklar", "unklar": "unklar", "": "unklar",
          "projekt": PROJEKT, "vom projekt geliefert": PROJEKT}


def normal(art) -> str:
    """Bringt eine Schreibweise auf eine bekannte Art (unbekannte Texte bleiben unverändert)."""
    if art is None:
        return "unklar"
    s = str(art).strip()
    for k in _INFO:
        if k.lower() == s.lower():
            return k
    if s.lower().startswith("dinov3"):
        return DINO
    return _ALIAS.get(s.lower(), s)


def info(art) -> dict:
    """{art, stufe, kurz, text, ok} für eine Lizenz; unbekannte Texte → Warnung „unklar“."""
    a = normal(art)
    if a in _INFO:
        stufe, kurz, text = _INFO[a]
    else:
        stufe, kurz, text = "warnung", f"{a} – unbekannte Lizenz", f"„{a}“ kenne ich nicht – bitte die Bedingungen selbst prüfen."
    return {"art": a, "stufe": stufe, "kurz": kurz, "text": text, "ok": stufe == "ok"}


def schlimmste(stufen) -> str:
    return max(stufen, key=lambda s: _RANG.get(s, 0), default="ok")


def ampel(stufe: str):
    """Für die Prüfliste: True (ok), None (orange = Hinweis), False (rot = Warnung). Sperrt nichts."""
    return True if stufe == "ok" else (None if stufe == "hinweis" else False)


def aus_manifest(lizenz: dict | None) -> list[dict]:
    """Alle Lizenz-Infos eines Manifest-Blocks ``{art, hinweise, urheber?, quelle_url?}``."""
    lz = lizenz or {}
    out = [info(lz.get("art"))]
    if any("dinov3" in str(h).lower() for h in lz.get("hinweise") or []):
        out.append(info(DINO))
    for i in out:
        i["urheber"], i["quelle_url"] = lz.get("urheber") or "", lz.get("quelle_url") or ""
    return out


def aus_quellen(modell_dir) -> list[dict]:
    """Lizenzen der importierten Quelldateien eines Modells (quellen/quellen.json), die nicht „eigen“ sind."""
    daten = d.json_lesen(Path(modell_dir) / "quellen" / "quellen.json", [])
    out = []
    for q in daten if isinstance(daten, list) else []:
        a = normal(q.get("lizenz", "eigen"))
        if a == "eigen":
            continue
        i = info(a)
        i.update(datei=q.get("datei", ""), urheber=q.get("urheber") or "", quelle_url=q.get("quelle_url") or "")
        out.append(i)
    return out


def zusammenfassung(lizenz: dict | None, modell_dir=None) -> dict:
    """Gesamtbild für Prüfliste, MCP und Anzeige: {stufe, ok, kurz, text, eintraege}."""
    eintr = aus_manifest(lizenz)
    manifest_art = eintr[0]["art"]
    quellen = aus_quellen(modell_dir) if modell_dir else []
    alle = eintr + [q for q in quellen if q["art"] != manifest_art or q["art"] == "unklar"]
    stufe = schlimmste(i["stufe"] for i in alle)
    sicht = [i for i in alle if i["stufe"] != "ok"] or alle[:1]
    kurz = sicht[0]["kurz"] if len(sicht) == 1 else " · ".join(sorted({i["art"] for i in sicht}))
    text = " ".join(dict.fromkeys(i["text"] + (f" (Datei: {i['datei']})" if i.get("datei") else "") for i in sicht))
    return {"stufe": stufe, "ok": stufe == "ok", "kurz": kurz, "text": text, "eintraege": alle}


def credits_block(lizenz: dict | None) -> str:
    """Hinweisblock (Markdown-Zeilen) für CREDITS.md zu NC/ND/SA usw.; leer bei nichts Besonderem."""
    z = zusammenfassung(lizenz)
    return "\n".join(f"  - {i['text']}" for i in z["eintraege"] if i["stufe"] != "ok")


def fuer_version(modell_dir, eingaben, hinweise=None) -> dict:
    """Lizenzblock fürs Manifest einer neuen Version: übernimmt Lizenz, Urheber und Quelle der Eingabedatei
    aus quellen/quellen.json (sonst „eigen“). Sperrt nichts, trägt die Angaben nur weiter."""
    block = {"art": "eigen", "hinweise": list(hinweise or [])}
    daten = d.json_lesen(Path(modell_dir) / "quellen" / "quellen.json", []) if modell_dir else []
    namen = {Path(str(e)).name for e in eingaben or []}
    for q in reversed(daten if isinstance(daten, list) else []):
        if Path(str(q.get("datei", ""))).name in namen:
            block["art"] = normal(q.get("lizenz", "eigen"))
            for k in ("urheber", "quelle_url"):
                if q.get(k):
                    block[k] = q[k]
            break
    return block
