"""MCP-Werkzeuge für Rezeptbuch und Bauplan-Archiv (WB1). mcp_server.py bindet sie mit einem kleinen Block ein.

Rezepte: rezepte_suchen, rezept_holen (mit Vorlage-Code), rezept_anlegen (nur Vorschlag – Timo gibt in der App frei),
rezept_vorbild (gelungene Version als Vorbild merken). Import/Export bleibt Timo in der App vorbehalten.
Bauplan: bauplan_ablegen (Erzeuger-Skripte zur Version), bauplan_nachtragen (aus dem Manifest-Text, Standard nur prüfen),
bauplan_lesen."""
from __future__ import annotations

import base64
import json
from pathlib import Path

from core.dienste import bauplan, rezepte

_S = {"type": "string"}
_ORT = {"type": "string", "enum": ["werkstatt", "projekt"], "description": "Standard werkstatt; projekt braucht projekt"}
_VERSION = {"type": "integer", "description": "Standard: neueste"}


def _schema(props: dict, req: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": req}


TOOLS = [
    ("rezepte_suchen", "Rezeptbuch durchsuchen: erprobte Bauweisen je Modellart (" + ", ".join(rezepte.ARTEN) +
     ") mit Bausteinen, Dreiecksbudgets und lauffähiger Vorlage. VOR jedem neuen Modell aufrufen. Ohne text: alle. "
     "Nur freigegebene, aktive Rezepte. luecke=true heißt: dafür gibt es noch keinen Baustein.",
     _schema({"text": {"type": "string", "description": "Volltext, z. B. „Treppe Geländer“"},
              "art": {"type": "string", "enum": list(rezepte.ARTEN)}, "schlagwort": _S, "projekt": _S}, []), True),
    ("rezept_holen", "Ein Rezept vollständig: Beschreibung, Bausteine, Parameter, Tipps, Budgets, README, Vorlage-Code "
     "(vorlage.py) mit Aufrufzeile und – mit projekt – Vorbilder (abgenommene Versionen mit Bauplan und Vorschaubild).",
     _schema({"id": _S, "projekt": _S}, ["id"]), True),
    ("rezept_anlegen", "Neues Rezept VORSCHLAGEN (z. B. nach einer gelungenen, abgenommenen Bauweise). Es ist erst nach "
     "Timos Freigabe in der App (🧠 Wissen → Rezepte) nutzbar. rezept = {id?, titel, art, beschreibung, schlagwoerter, "
     "bausteine, budgets {datei: Dreiecke}, parameter {}, tipps []}. Allgemeine Rezepte ohne Projektnamen in die "
     "Werkstatt, projektbezogene ins Projekt.",
     _schema({"rezept": {"type": "object"}, "vorlage": {"type": "string", "description": "Python-Code der Vorlage"},
              "readme": _S, "ort": _ORT, "projekt": _S, "ersetzen": {"type": "boolean"}},
             ["rezept"]), False),
    ("rezept_vorbild", "Eine gelungene Version als Vorbild eines Rezepts eintragen (Projekt). Am besten nach der Abnahme "
     "und mit Bauplan (erzeuger/), damit die nächste KI das Skript ansehen kann. entfernen=true trägt wieder aus.",
     _schema({"projekt": _S, "rezept": _S, "bereich": _S, "modell": _S, "version": {"type": "integer"}, "notiz": _S,
              "entfernen": {"type": "boolean"}}, ["projekt", "rezept", "bereich", "modell", "version"]), False),
    ("bauplan_ablegen", "Bauplan einer Version ablegen: Kopien der Erzeuger-Skripte nach versionen/vN/erzeuger/ plus "
     "erzeuger.json (Herkunft, sha256, benutzte Bausteine mit Git-Commit, Aufruf, Parameter). Schreibgeschützt; ein "
     "vorhandener Bauplan wird nur ergänzt. Bausteine des Programms werden belegt, nicht kopiert. Beim Ablegen per "
     "versionen.manifest_schreiben passiert das automatisch für Skripte aus parameter.erzeuger und das laufende Skript.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "version": _VERSION,
              "dateien": {"type": "array", "items": {"type": ["string", "object"]},
                          "description": "Pfade (absolut oder relativ zum Knet-O-MatI-Ordner) oder {pfad, rolle}"},
              "aufruf": {"type": "string", "description": "Aufrufzeile, mit der gebaut wurde"}, "notiz": _S,
              "parameter": {"type": "object"}, "rezept": {"type": "string", "description": "id des genutzten Rezepts"},
              "wer": _S}, ["projekt", "bereich", "modell", "dateien"]), False),
    ("bauplan_nachtragen", "Bauplan für bestehende Versionen aus dem Manifest-Text (parameter.erzeuger, werkzeug, skript, "
     "skripte) nachtragen. Standard: nur prüfen (zeigt gefundene/fehlende Skripte und ob sie nach dem Ablegen geändert "
     "wurden). schreiben=true legt ab. Ohne modell: alle Versionen des Projekts bzw. Bereichs (Übersicht).",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "version": {"type": "integer"},
              "schreiben": {"type": "boolean"}, "wer": _S}, ["projekt"]), False),
    ("bauplan_lesen", "Bauplan einer Version lesen (erzeuger.json); inhalt=true liefert den Code der Skripte mit.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "version": _VERSION, "inhalt": {"type": "boolean"}},
             ["projekt", "bereich", "modell"]), True),
]
NAMEN = {t[0] for t in TOOLS}


def _text(obj) -> dict:
    t = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2, default=str)
    return {"content": [{"type": "text", "text": t}]}


def _vd(a: dict) -> Path:
    from core.dienste import projekte
    md = projekte.modell_pfad(a["projekt"], a["bereich"], a["modell"])
    vs = projekte.versionen_liste(md)
    n = a.get("version", vs[-1] if vs else None)
    if n is None:
        raise ValueError("Das Modell hat noch keine Version")
    return projekte.version_pfad(a["projekt"], a["bereich"], a["modell"], int(n))


def _bild(pfad: str, breite: int = 384) -> dict | None:
    try:
        from core.dienste import vorbereitung
        return {"type": "image", "mimeType": "image/png",
                "data": base64.b64encode(vorbereitung.bild_klein(pfad, breite)).decode()}
    except Exception:  # noqa: BLE001
        try:
            return {"type": "image", "mimeType": "image/png", "data": base64.b64encode(Path(pfad).read_bytes()).decode()}
        except OSError:
            return None


def _versionen(projekt: str, bereich: str | None, modell: str | None):
    from core.dienste import projekte
    basis = projekte.projekt_pfad(projekt) / "bereiche"
    muster = f"{bereich or '*'}/{modell or '*'}/versionen/v*"
    return sorted((p for p in basis.glob(muster) if (p / "manifest.json").is_file()),
                  key=lambda p: (p.parent.parent.parent.name, p.parent.parent.name, int(p.name[1:])))


def aufruf(name: str, a: dict) -> dict:
    if name == "rezepte_suchen":
        treffer = rezepte.suchen(a.get("text", ""), a.get("art"), a.get("schlagwort"), a.get("projekt"))
        return _text({"anzahl": len(treffer), "arten": rezepte.ARTEN, "rezepte": [rezepte.kurz(r) for r in treffer],
                      "weiter": "rezept_holen(id) liefert Vorlage-Code, Tipps und Vorbilder"})
    if name == "rezept_holen":
        r = rezepte.holen(a["id"], a.get("projekt"), fuer_ki=True)
        aus = {k: v for k, v in r.items() if k not in ("pfad", "bilder", "status_herkunft")}
        aus["vorbilder"] = [{k: v for k, v in vb.items() if k != "bilder"} for vb in r.get("vorbilder") or []]
        teile = [{"type": "text", "text": json.dumps(aus, ensure_ascii=False, indent=2, default=str)}]
        for p in (r.get("bilder") or [])[:1] + [vb["bilder"][0] for vb in r.get("vorbilder") or [] if vb.get("bilder")][:2]:
            b = _bild(p)
            if b:
                teile.append(b)
        return {"content": teile}
    if name == "rezept_anlegen":
        r = rezepte.anlegen(a["rezept"], a.get("vorlage", ""), a.get("readme", ""), a.get("projekt"),
                            a.get("ort") or "werkstatt",
                            von="ki", ersetzen=bool(a.get("ersetzen")))
        return _text({**rezepte.kurz(r), "hinweis": "Als Vorschlag abgelegt – Timo gibt es in der App unter "
                                                    "🧠 Wissen → Rezepte frei; vorher ist es für die KI nicht nutzbar."})
    if name == "rezept_vorbild":
        if a.get("entfernen"):
            return _text({"entfernt": rezepte.vorbild_entfernen(a["projekt"], a["rezept"], a["bereich"], a["modell"],
                                                                 a["version"])})
        return _text(rezepte.vorbild_eintragen(a["projekt"], a["rezept"], a["bereich"], a["modell"], a["version"],
                                               a.get("notiz", ""), von="ki"))
    if name == "bauplan_ablegen":
        vd = _vd(a)
        idx = bauplan.erzeuger_ablegen(vd, a["dateien"], a.get("aufruf", ""), a.get("notiz", ""), a.get("parameter"),
                                       a.get("rezept"), a.get("wer", ""))
        return _text({"version": vd.name, "bauplan": bauplan._zusammenfassung(idx), "fehlt": idx.get("fehlt", [])})
    if name == "bauplan_nachtragen":
        schreiben = bool(a.get("schreiben"))
        if a.get("modell"):
            if not a.get("bereich"):
                raise ValueError("Mit modell bitte auch bereich angeben")
            ziele = [_vd(a)] if a.get("version") is not None else _versionen(a["projekt"], a["bereich"], a["modell"])
        else:
            ziele = _versionen(a["projekt"], a.get("bereich"), None)
        ergebnisse = []
        for vd in ziele:
            try:
                r = bauplan.nachtragen(vd, nur_pruefen=not schreiben, wer=a.get("wer", ""))
            except Exception as e:  # noqa: BLE001
                r = {"fehler": str(e)}
            if not r.get("texte") and not r.get("schon_vorhanden") and not r.get("fehler"):
                continue                                       # Version ohne Skript-Hinweis (KI, Nacharbeit …)
            ergebnisse.append({"bereich": vd.parent.parent.parent.name, "modell": vd.parent.parent.name,
                               "version": int(vd.name[1:]), **r})
        zus = {"versionen": len(ergebnisse), "schon_vorhanden": sum(1 for e in ergebnisse if e.get("schon_vorhanden")),
               "mit_fund": sum(1 for e in ergebnisse if e.get("dateien")),
               "geschrieben": sum(1 for e in ergebnisse if e.get("geschrieben")),
               "mit_fehlenden": sum(1 for e in ergebnisse if e.get("fehlt")),
               "nach_ablage_geaendert": sum(1 for e in ergebnisse if e.get("hinweise"))}
        return _text({"nur_pruefen": not schreiben, "zusammenfassung": zus, "ergebnisse": ergebnisse})
    if name == "bauplan_lesen":
        vd = _vd(a)
        idx = bauplan.lesen(vd, bool(a.get("inhalt")))
        if idx is None:
            return _text({"version": vd.name, "bauplan": None,
                          "hinweis": "Kein Bauplan – bauplan_nachtragen(projekt, bereich, modell) zeigt, was sich finden lässt"})
        return _text({"version": vd.name, "bauplan": idx})
    raise ValueError(f"Unbekanntes Werkzeug: {name}")
