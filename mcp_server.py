#!/usr/bin/env python3
"""Knet-O-MatI MCP-Server – stdio, JSON-RPC 2.0, eine Nachricht pro Zeile (kein mcp-Paket).

Schreibt nur über core/dienste. Es gibt bewusst kein Werkzeug zum Abnehmen.
Einrichten:  claude mcp add --scope user knetomati -- python <pfad>/mcp_server.py
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

PROG = Path(__file__).resolve().parent
sys.path.insert(0, str(PROG))

PROTOCOL_DEFAULT = "2025-06-18"
VERSION = "0.1.0"

INSTRUCTIONS = """Knet-O-MatI: lokale Werkstatt für 3D-Modelle (Projekt → Bereich → Modell → Version).
Ablauf: projekte → projekt_baum(projekt) → auftrag_anlegen(projekt, titel, masse, …) legt einen Auftrag im Status
„eingang“ an; Timo gibt frei, die Werkstatt erzeugt das Modell und Timo nimmt in der App ab. Du kannst nicht abnehmen.
modell_info zeigt Manifest und GLB-Daten (Dreiecke, Maße in Metern), lieferungen die fertig bereitgestellten Modelle.
Feedback: feedback_liste → feedback_holen → feedback_status(id, in_bearbeitung) → umsetzen → feedback_status(id, erledigt, antwort)."""

_S = {"type": "string"}
_MASS = {"type": "array", "items": {"type": "object", "properties": {
    "was": {"type": "string", "enum": ["hoehe", "laenge", "breite", "tiefe", "grundriss"]},
    "wert": {"type": "number"}, "wert2": {"type": ["number", "null"]},
    "einheit": {"type": "string", "enum": ["m", "cm", "mm"]},
    "art": {"type": "string", "enum": ["genau", "hoechstens", "mindestens", "bereich"]}},
    "required": ["was", "wert"]}}


_PLAETZE = {"type": "array", "items": {"type": "string"},
            "description": "Benannte Materialplätze des Modells, z. B. [\"ConcreteDark\", \"Concrete\", \"Steel\", \"Team\", \"LightWarm\"]. "
                           "Das Programm ordnet nach dem Kneten jede Fläche per Farbe einem Platz zu und legt je Platz ein benanntes Material an "
                           "(Team-Plätze sind umfärbbar markiert)."}


def _schema(props: dict, req: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": req}


TOOLS = [
    ("projekte", "Alle Projekte auflisten.", _schema({}, []), True),
    ("projekt_baum", "Bereiche, Modelle, Status und Versionen eines Projekts.", _schema({"projekt": _S}, ["projekt"]), True),
    ("auftraege", "Aufträge eines Projekts, optional nach Status gefiltert.",
     _schema({"projekt": _S, "status": {"type": "string"}}, ["projekt"]), True),
    ("auftrag_anlegen", "Neuen Auftrag anlegen (Status eingang; Timo gibt frei).",
     _schema({"projekt": _S, "titel": _S, "bereich": _S, "modell": _S,
              "weg": {"type": "string", "enum": ["ki", "skript", "hand", "fremd"]},
              "masse": _MASS, "max_dreiecke": {"type": "integer"}, "beschreibung": _S,
              "absender": _S, "nacht": {"type": "boolean"}, "materialplaetze": _PLAETZE}, ["projekt", "titel"]), False),
    ("auftrag_lesen", "Einen Auftrag als JSON und Markdown lesen.",
     _schema({"projekt": _S, "auftrag": _S}, ["projekt", "auftrag"]), True),
    ("modell_info", "Modell: modell.json, Versionen, Manifest und GLB-Daten (Dreiecke, Maße in m) einer Version (Standard: neueste).",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "version": {"type": "integer"}},
             ["projekt", "bereich", "modell"]), True),
    ("lieferungen", "Bereitgestellte (abgenommene, eingefrorene) Lieferungen eines Projekts.",
     _schema({"projekt": _S}, ["projekt"]), True),
    ("kneten", "Bild zu 3D: legt Modell und freigegebenen KI-Auftrag an (Projekt Standard „Schnelltests“, Bereich „Allgemein“).",
     _schema({"bild": _S, "anweisung": _S, "projekt": _S,
              "qualitaet": {"type": "string", "description": "schnell (512, Entwurf) oder gut (1024, Standard)"},
              "max_dreiecke": {"type": "integer"},
              "masse": {"type": "array", "description": "Maße: [{was: hoehe|breite|tiefe|laenge|grundriss, wert, wert2, "
                        "einheit: m|cm|mm, art: genau|hoechstens|mindestens|bereich}]", "items": {"type": "object"}},
              "materialplaetze": _PLAETZE},
             ["bild"]), False),
    ("modell_lesen", "Alles zur Vorbereitung eines Modells: Einstellungen, Anweisung, Quellen mit Pfaden und Bild-Markierungen, "
     "Versionen mit Manifest und 3D-Markierungen, Vorschau-PNGs; liefert Eingabebild und letzte Vorschau als Bild mit.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S}, ["projekt", "bereich", "modell"]), True),
    ("auftrag_freigeben", "Auftrag freigeben (Status freigegeben); das offene Programm holt ihn ab und knetet. "
     "Optional Einstellungen (aufloesung, max_dreiecke, textur, varianten, weg) und Anweisung setzen.",
     _schema({"projekt": _S, "auftrag_id": _S, "einstellungen": {"type": "object"}, "anweisung": _S},
             ["projekt", "auftrag_id"]), False),
    ("bild_bearbeitet_ablegen", "Von der KI bearbeitete Bildfassung als neue Eingabe ablegen (art ki_eingabe, wird aktuelle Eingabe).",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "pfad": _S, "notiz": _S},
             ["projekt", "bereich", "modell", "pfad"]), False),
    ("markierung_erledigt", "Markierung abhaken: mit version = 3D-Markierung, ohne = Bildmarkierung (optional bild = Quelldatei).",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "nr": {"type": "integer"},
              "version": {"type": "integer"}, "notiz": _S, "bild": _S},
             ["projekt", "bereich", "modell", "nr"]), False),
    ("version_bewerten", "Prüfliste einer Version (Standard: neueste) gegen den Auftrag. Kein Abnehmen.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "version": {"type": "integer"}, "auftrag": _S},
             ["projekt", "bereich", "modell"]), True),
    ("feedback_liste", "Feedback der Nutzer auflisten.", _schema({"status": {"type": "string"}}, []), True),
    ("feedback_holen", "Ein Feedback mit Text, Protokoll und Bildschirmfoto holen.",
     _schema({"id": _S}, ["id"]), True),
    ("feedback_status", "Feedback-Status setzen (neu|in_bearbeitung|erledigt) mit kurzer Antwort.",
     _schema({"id": _S, "status": {"type": "string", "enum": ["neu", "in_bearbeitung", "erledigt"]},
              "antwort": _S}, ["id", "status"]), False),
]


def tools() -> list[dict]:
    return [{"name": n, "description": h, "inputSchema": s, "annotations": {"readOnlyHint": ro}}
            for n, h, s, ro in TOOLS]


def _text(obj) -> dict:
    t = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": t}]}


def _fehler(msg: str) -> dict:
    return {"content": [{"type": "text", "text": "Fehler: " + msg}], "isError": True}


def call_tool(name: str, args: dict) -> dict:
    from core.dienste import (auftraege, feedback, glb, lieferung, projekte, versionen)
    a = dict(args or {})
    try:
        if name == "projekte":
            return _text(projekte.liste())
        if name == "projekt_baum":
            return _text(projekte.baum(a["projekt"]))
        if name == "auftraege":
            return _text(auftraege.liste(a["projekt"], a.get("status")))
        if name == "auftrag_anlegen":
            daten = {k: v for k, v in a.items() if k != "projekt"}
            daten.setdefault("absender", "claude")
            return _text(auftraege.anlegen(a["projekt"], daten))
        if name == "auftrag_lesen":
            return _text({"auftrag": auftraege.lade(a["projekt"], a["auftrag"]),
                          "markdown": auftraege.markdown(a["projekt"], a["auftrag"])})
        if name == "modell_info":
            md = projekte.modell_pfad(a["projekt"], a["bereich"], a["modell"])
            vs = projekte.versionen_liste(md)
            out = {"modell": json.loads((md / "modell.json").read_text(encoding="utf-8")), "versionen": vs}
            n = a.get("version", vs[-1] if vs else None)
            if n is not None:
                vd = projekte.version_pfad(a["projekt"], a["bereich"], a["modell"], n)
                out["version"] = n
                try:
                    out["manifest"] = versionen.manifest_lesen(vd)
                except FileNotFoundError:
                    out["manifest"] = None
                if (vd / "modell.glb").is_file():
                    out["glb"] = glb.info(vd / "modell.glb")
                out["markierungen"] = versionen.markierungen_lesen(vd)
            return _text(out)
        if name == "lieferungen":
            return _text(lieferung.liste(a["projekt"]))
        if name == "kneten":
            from core.dienste import schnell
            return _text(schnell.schnell_auftrag(a["bild"], a.get("anweisung", ""),
                                                 a.get("projekt") or "Schnelltests", a.get("qualitaet"),
                                                 a.get("max_dreiecke"), a.get("masse"), a.get("materialplaetze")))
        if name == "modell_lesen":
            from core.dienste import vorbereitung
            r = vorbereitung.modell_lesen(a["projekt"], a["bereich"], a["modell"])
            teile = [{"type": "text", "text": json.dumps(r, ensure_ascii=False, indent=2)}]
            import base64
            for b in r["bilder"]:
                try:
                    teile.append({"type": "image", "mimeType": "image/png",
                                  "data": base64.b64encode(vorbereitung.bild_klein(b)).decode()})
                except Exception:  # noqa: BLE001
                    teile.append({"type": "text", "text": f"(Bild nicht lesbar: {b})"})
            return {"content": teile}
        if name == "auftrag_freigeben":
            from core.dienste import vorbereitung
            return _text(vorbereitung.auftrag_freigeben(a["projekt"], a["auftrag_id"],
                                                        a.get("einstellungen"), a.get("anweisung")))
        if name == "bild_bearbeitet_ablegen":
            from core.dienste import vorbereitung
            return _text(vorbereitung.bild_bearbeitet_ablegen(
                a["projekt"], a["bereich"], a["modell"], str(Path(a["pfad"]).expanduser()), a.get("notiz", "")))
        if name == "markierung_erledigt":
            from core.dienste import vorbereitung
            return _text(vorbereitung.markierung_erledigt(a["projekt"], a["bereich"], a["modell"], a["nr"],
                                                          a.get("version"), a.get("notiz", ""), a.get("bild")))
        if name == "version_bewerten":
            from core.dienste import vorbereitung
            return _text(vorbereitung.version_bewerten(a["projekt"], a["bereich"], a["modell"],
                                                       a.get("version"), a.get("auftrag")))
        if name == "feedback_liste":
            return _text(feedback.liste(a.get("status")))
        if name == "feedback_holen":
            f = feedback.holen(a["id"])
            teile = [{"type": "text", "text": json.dumps({k: v for k, v in f.items() if k != "bild_pfad"},
                                                          ensure_ascii=False, indent=2)}]
            if f.get("bild_pfad"):
                import base64
                teile.append({"type": "image", "mimeType": "image/png",
                              "data": base64.b64encode(Path(f["bild_pfad"]).read_bytes()).decode()})
            return {"content": teile}
        if name == "feedback_status":
            return _text(feedback.status_setzen(a["id"], a["status"], a.get("antwort", "")))
        return _fehler(f"Unbekanntes Werkzeug: {name}")
    except KeyError as e:
        return _fehler(f"Pflichtangabe fehlt: {e.args[0]}")
    except (FileNotFoundError, ValueError, PermissionError) as e:
        return _fehler(str(e))
    except Exception as e:  # noqa: BLE001
        print(traceback.format_exc(), file=sys.stderr, flush=True)
        return _fehler(f"{type(e).__name__}: {e}")


def handle(msg: dict):
    """Eine JSON-RPC-Nachricht verarbeiten; None für Benachrichtigungen."""
    mid = msg.get("id")
    methode = msg.get("method")
    if mid is None:
        return None
    if methode == "initialize":
        ver = (msg.get("params") or {}).get("protocolVersion") or PROTOCOL_DEFAULT
        res = {"protocolVersion": ver, "capabilities": {"tools": {}},
               "serverInfo": {"name": "knetomati", "version": VERSION}, "instructions": INSTRUCTIONS}
    elif methode == "ping":
        res = {}
    elif methode == "tools/list":
        res = {"tools": tools()}
    elif methode == "tools/call":
        p = msg.get("params") or {}
        res = call_tool(p.get("name", ""), p.get("arguments") or {})
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Methode unbekannt: {methode}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": res}


def main() -> None:
    for zeile in sys.stdin:
        zeile = zeile.strip()
        if not zeile:
            continue
        try:
            antwort = handle(json.loads(zeile))
        except json.JSONDecodeError:
            antwort = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Ungültiges JSON"}}
        if antwort is not None:
            sys.stdout.write(json.dumps(antwort, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
