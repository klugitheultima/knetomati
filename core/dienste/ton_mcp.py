"""MCP-Werkzeuge für „Ton kneten“ (AU1). mcp_server.py bindet sie mit einem kleinen Block ein.

ton_liste, ton_ansehen (Kennzahlen + Wellenform/Spektrogramm als Bild), ton_bearbeiten (Regler → neue Version),
ton_anlegen (Datei → Ton-Objekt; Text → Aufnahmezeile bzw. Ton-Auftrag). Kein Werkzeug zum Abnehmen."""
from __future__ import annotations

import base64
import json

from core.dienste import ton

_S = {"type": "string"}
_TON = {"type": "string", "description": "Ton-ID, auch als „ton:<id>“ (so steht sie im Chat-Bezug)"}
_REGLER = {"type": "object", "description": "Regler: " + ", ".join(
    f"{k} ({v[0]}, {v[1]:g}…{v[2]:g} {v[5]}, Standard {v[3]:g})" for k, v in ton.REGLER.items())
    + ". Bei Stimmen wirken funk und hall nur im Vorhören (Lieferung trocken)."}


def _schema(props: dict, req: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": req}


TOOLS = [
    ("ton_liste", "Ton-Objekte eines Projekts (Geräusche, Stimmen, Musik, Ambiente) mit Art, Status, Länge, LUFS, "
     "True Peak und Versionen. Optional nach Art filtern; zeilen=true liefert zusätzlich die Aufnahmeliste (Sprechtexte).",
     _schema({"projekt": _S, "art": {"type": "string", "enum": list(ton.ARTEN)}, "zeilen": {"type": "boolean"}},
             ["projekt"]), True),
    ("ton_ansehen", "Ein Ton-Objekt „sehen“, ohne es zu hören: Kennzahlen (Länge, LUFS-I, True Peak, Spitze, LRA), "
     "Prüfpunkte gegen das Projektprofil (Lautheitsklasse, −1 dBTP, Freigabe/Lizenz), Regler-Stellungen, Wünsche mit "
     "Zeitstelle und die Wellenform als Bild; spektrogramm=true zusätzlich das Spektrogramm.",
     _schema({"projekt": _S, "ton": _TON, "version": {"type": "integer", "description": "Standard: neueste"},
              "spektrogramm": {"type": "boolean"}}, ["projekt", "ton"]), True),
    ("ton_bearbeiten", "Regler-Parameter auf eine Version anwenden (ffmpeg) → neue Version zur Abnahme. Nichts wird "
     "automatisch normalisiert; Lautheit nur über lautstaerke_db angleichen. wunsch_erledigt=[nr] hakt Wünsche ab.",
     _schema({"projekt": _S, "ton": _TON, "regler": _REGLER, "version": {"type": "integer", "description": "Basis, Standard: neueste"},
              "notiz": _S, "wunsch_erledigt": {"type": "array", "items": {"type": "integer"}}},
             ["projekt", "ton", "regler"]), False),
    ("ton_anlegen", "Ton anlegen. Mit datei (WAV/OGG/MP3/FLAC): neues Ton-Objekt mit v1 (Master 48 kHz/24 bit; Musik braucht "
     "lizenz). Ohne datei, art=stimme: text wird eine Zeile der Aufnahmeliste (line_id, rolle, sprache, untertitel) – "
     "Timo spricht sie in der App ein. Ohne datei, sonst: leeres Ton-Objekt + Auftrag (ziel ton) mit text als Beschreibung.",
     _schema({"projekt": _S, "name": _S, "art": {"type": "string", "enum": list(ton.ARTEN)}, "datei": _S, "text": _S,
              "bereich": _S, "klasse": {"type": "string", "enum": list(ton.KLASSEN)}, "gruppe": _S, "aktion": _S,
              "rolle": _S, "line_id": _S, "sprache": _S, "untertitel": _S, "lizenz": _S,
              "bezug": {"type": "object", "description": "{modell, clip} – Geräusch gehört zu einem 3D-Modell/Clip"}},
             ["projekt", "art"]), False),
]
NAMEN = {t[0] for t in TOOLS}


def _text(obj) -> dict:
    return {"content": [{"type": "text", "text": obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2)}]}


def _bild(png: bytes) -> dict:
    return {"type": "image", "mimeType": "image/png", "data": base64.b64encode(png).decode()}


def aufruf(name: str, a: dict) -> dict:
    p = a["projekt"]
    if name == "ton_liste":
        out = {"toene": ton.liste(p, a.get("art"))} if a.get("zeilen") else ton.liste(p, a.get("art"))
        if a.get("zeilen"):
            out["zeilen"] = ton.zeilen(p)
        return _text(out)
    if name == "ton_ansehen":
        t = ton.lade(p, a["ton"])
        vd = ton.version_pfad(p, a["ton"], a.get("version"))
        man = ton.manifest_lesen(vd)
        ws = ton.wuensche(vd)
        info = {"ton": {k: v for k, v in t.items() if k != "manifest"}, "version": int(vd.name[1:]),
                "messung": man.get("messung"), "pruefung": ton.pruefung(p, man), "regler": man.get("regler"),
                "nur_vorschau": man.get("nur_vorschau"), "status": man.get("status"), "wuensche": ws,
                "profil": {"klasse": man.get("klasse"), "ziel_lufs": ton.ziel_lufs(p, man.get("klasse") or "")}}
        inhalt = _text(info)
        marken = [w["zeit_s"] for w in ws if w.get("zeit_s") is not None and not w.get("erledigt")]
        inhalt["content"].append(_bild(ton.wellenform_png(vd / "ton.wav", marken=marken)))
        if a.get("spektrogramm"):
            inhalt["content"].append(_bild(ton.spektrogramm_png(vd / "ton.wav")))
        return inhalt
    if name == "ton_bearbeiten":
        erg = ton.bearbeiten(p, a["ton"], a.get("regler") or {}, a.get("version"), a.get("notiz", ""), quelle_art="ki")
        for nr in a.get("wunsch_erledigt") or []:
            try:
                ton.wunsch_erledigt(p, a["ton"], nr, a.get("version"))
            except FileNotFoundError:
                pass
        return _text({"version": erg["version"], "messung": erg["manifest"]["messung"],
                      "pruefung": erg["manifest"]["pruefung"], "kette": erg["manifest"].get("kette")})
    if name == "ton_anlegen":
        art = a.get("art", "sfx")
        felder = {k: a[k] for k in ("klasse", "gruppe", "aktion", "rolle", "line_id", "sprache", "untertitel", "lizenz",
                                    "bezug") if a.get(k)}
        if a.get("datei"):
            name_ = a.get("name") or a["datei"].rsplit("/", 1)[-1].rsplit(".", 1)[0]
            if art == "musik":
                t = ton.musik_hochladen(p, a["datei"], a.get("lizenz", ""), titel=name_, gruppe=a.get("gruppe", ""))
            else:
                t = ton.anlegen(p, name_, art, bereich=a.get("bereich"), datei=a["datei"], quelle_art="ki", **felder)
            return _text({"ton": t["id"], "schluessel": t["schluessel"], "versionen": t["versionen"],
                          "messung": (t.get("manifest") or {}).get("messung")})
        text = str(a.get("text") or "").strip()
        if not text:
            raise ValueError("datei oder text angeben")
        if art == "stimme":
            z = ton.zeile_hinzu(p, text, a.get("rolle", ""), a.get("line_id", ""), a.get("sprache", "de"),
                                a.get("untertitel", ""))
            return _text({"zeile": z, "hinweis": "Steht in der Aufnahmeliste – Timo spricht sie in der App ein."})
        auftrag = ton.auftrag_anlegen(p, a.get("name") or text[:40], art, text, absender="ki", **felder)
        return _text({"auftrag": auftrag, "hinweis": "Ton-Objekt und Auftrag angelegt (Erzeugen kommt in Phase 2)."})
    raise ValueError(f"Unbekanntes Werkzeug: {name}")
