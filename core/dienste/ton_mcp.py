"""MCP-Werkzeuge für „Ton kneten“ (AU1). mcp_server.py bindet sie mit einem kleinen Block ein.

ton_liste, ton_ansehen (Kennzahlen + Wellenform/Spektrogramm als Bild), ton_bearbeiten (Regler → neue Version),
ton_anlegen (Datei → Ton-Objekt; Text → Aufnahmezeile bzw. Ton-Auftrag). Kein Werkzeug zum Abnehmen.

AU3: ton_erzeugen (Stable Audio 3 Small SFX → Varianten als Versionen), ton_an_clip (beilagen/ton.json einer 3D-Version),
ton_sprechen mit rolle/line_ids als Stapel (Qwen lädt einmal).

AU2 (Stimmen): ton_stimmen (Zielstimmen + Werkzeugstatus), ton_stimme_erfinden (nur synthetisch, Qwen3-TTS VoiceDesign),
ton_umwandeln (Seed-VC → neue Version), ton_sprechen (Qwen3-TTS → neue Version, Herkunft „tts“). Stimmen echter
Personen legt nur Timo in der App an (mit Einwilligung); ohne Einwilligung verweigern alle Werkzeuge die Stimme."""
from __future__ import annotations

import base64
import json

from core.dienste import stimmen, ton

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

_STIMME = {"type": "string", "description": "Zielstimme: „ref“ aus ton_stimmen (Projektstimme „<id>“, globale „global:<id>“)"}
_WARTEN = {"type": "number", "description": "Höchstens so viele Sekunden auf eine freie GPU warten (Standard 120). "
           "Die GPU wird nie jemandem weggenommen; ist sie belegt, kommt eine Meldung."}
TOOLS += [
    ("ton_stimmen", "Zielstimmen für Stimmumwandlung und Sprachausgabe (Projekt + global): Art (person = Aufnahme einer "
     "Person mit Einwilligung, synthetisch = von Qwen3-TTS erfunden), verwendbar (false = Einwilligung fehlt/widerrufen), "
     "Beschreibung. Dazu der Status der Werkzeuge (Seed-VC, Qwen3-TTS, deep-filter) und ob die GPU frei ist.",
     _schema({"projekt": _S}, ["projekt"]), True),
    ("ton_stimme_erfinden", "Neue SYNTHETISCHE Zielstimme: Qwen3-TTS VoiceDesign erfindet sie aus einer Beschreibung "
     "(z. B. „rauer älterer Hafenarbeiter, tiefe Stimme, langsam“) und speichert eine Referenz (5–30 s). Keine echten "
     "Personen nachbauen. Braucht die GPU (wartet höchstens warten_s). Stimmen echter Personen legt nur Timo in der App an.",
     _schema({"projekt": _S, "name": _S, "beschreibung": _S, "probetext": {"type": "string", "description":
              "Satz für die Referenz (Standard: neutraler Probetext, ≥ 5 s)"},
              "global": {"type": "boolean", "description": "true = für alle Projekte (Werkstatt)"},
              "sprache": {"type": "string", "enum": ["de", "en"]}, "warten_s": _WARTEN},
             ["projekt", "name", "beschreibung"]), False),
    ("ton_umwandeln", "Stimmumwandlung: eine Version eines Ton-Objekts (meist Timos Aufnahme) mit Seed-VC auf eine "
     "Zielstimme umrechnen → neue Version zur Abnahme (Herkunft „umwandlung“, Original bleibt). Betonung und Pausen "
     "bleiben, die Klangfarbe wird die der Zielstimme. Nur verwendbare Stimmen (Einwilligung bzw. synthetisch). "
     "Parameter: " + "; ".join(f"{k}: {v[0]} ({v[1]:g}…{v[2]:g}, Standard {v[3]:g}) – {v[6]}"
                              for k, v in stimmen.UMWANDLUNG_REGLER.items()),
     _schema({"projekt": _S, "ton": _TON, "stimme": _STIMME, "version": {"type": "integer", "description": "Standard: neueste"},
              "diffusion_steps": {"type": "integer"}, "cfg_rate": {"type": "number"}, "tonhoehe_hs": {"type": "integer"},
              "warten_s": _WARTEN}, ["projekt", "ton", "stimme"]), False),
    ("ton_sprechen", "Text ohne Aufnahme sprechen lassen: Qwen3-TTS mit einer SYNTHETISCHEN Zielstimme → neue Version "
     "(Herkunft „tts“). Ziel: line_id aus der Aufnahmeliste (legt das Ton-Objekt an), ton (neue Version) oder nur text "
     "(neues Ton-Objekt). angleichen (Standard true) gleicht das Ergebnis per Seed-VC an die Referenz der Stimme an, "
     "damit alle Zeilen der Figur gleich klingen.",
     _schema({"projekt": _S, "stimme": _STIMME, "line_id": _S, "ton": _TON, "text": _S,
              "sprache": {"type": "string", "enum": ["de", "en"]}, "angleichen": {"type": "boolean"}, "warten_s": _WARTEN,
              "rolle": {"type": "string", "description": "Stapel (AU3): alle Zeilen dieser Rolle sprechen – Qwen lädt "
                        "das Modell nur einmal"},
              "line_ids": {"type": "array", "items": {"type": "string"}, "description": "Stapel: genau diese Zeilen"},
              "nur_ohne_ton": {"type": "boolean", "description": "Stapel: nur Zeilen, die noch keinen Ton haben"}},
             ["projekt", "stimme"]), False),
]

# AU3: Geräusche erzeugen (Stable Audio 3 Small SFX über ComfyUI) und Ton an 3D-Clips hängen
from core.dienste import geraeusche, ton_clip  # noqa: E402

TOOLS += [
    ("ton_erzeugen", "Geräusch aus Text erzeugen: Stable Audio 3 Small SFX über ComfyUI (GPU) → je Variante eine neue "
     "Version zur Abnahme (Feld variante = {nr} im Spielpfad, Herkunft „stable_audio_3_small_sfx“, Lizenz Stability AI "
     "Community License + Gemma-Bedingungen im Manifest). prompt ENGLISCH (z. B. „rusty steel door opening slowly, "
     "creaking hinges, short reverb“); beschreibung = Timos deutscher Wunsch (fehlt prompt, wird grob übersetzt). "
     "Ohne ton: neues Ton-Objekt (art sfx, Lautheit sfx_kurz); mit ton: weitere Varianten bzw. mit varianten_nr eine "
     "Variante neu. Gemessen wird (kurze SFX: Spitze −6 bis −3 dBFS, True Peak ≤ −1 dBTP), nicht normalisiert. "
     "Läuft ComfyUI schon, geht es in deren Warteschlange; sonst wird ComfyUI wie beim Kneten gestartet und danach "
     "beendet. Wartet höchstens warten_s auf eine freie GPU.",
     _schema({"projekt": _S, "prompt": {"type": "string", "description": "Englischer Prompt fürs Modell"},
              "beschreibung": {"type": "string", "description": "Deutsche Beschreibung (für Timo, Manifest)"},
              "name": _S, "ton": _TON, "auftrag": {"type": "string", "description": "Ton-Auftrag (geht auf „abnahme“)"},
              "dauer_s": {"type": "number", "description": f"{geraeusche.DAUER_MIN:g}–{geraeusche.DAUER_MAX:g} s, Standard 3"},
              "varianten": {"type": "integer", "description": f"1–{geraeusche.VARIANTEN_MAX}, Standard 3"},
              "varianten_nr": {"type": "array", "items": {"type": "integer"},
                               "description": "nur diese Varianten (neu) erzeugen, z. B. [2]"},
              "seed": {"type": "integer"}, "steps": {"type": "integer", "description": "Standard 8"},
              "klasse": {"type": "string", "enum": list(ton.KLASSEN)}, "art": {"type": "string", "enum": ["sfx", "ambiente"]},
              "gruppe": _S, "aktion": _S, "bezug": {"type": "object", "description": "{modell, clip}"},
              "warten_s": _WARTEN}, ["projekt"]), False),
    ("ton_an_clip", "Ton an einen 3D-Clip hängen: schreibt bzw. prüft beilagen/ton.json (format 1) einer Modellversion. "
     "Mit ton (+ clip und zeit_s ab Clipstart, oder zustand für Dauerbetrieb; knoten = lokaler Knotenpfad; art "
     "einmal|start|stop; bei Schleifen loop_id) wird ein Ereignis gebaut – dateien = Lieferpfade aller Varianten des "
     "Tons. ereignisse = fertige Ereignisse, entfernen = IDs löschen, nur_pruefen = nichts schreiben. Gleiche id "
     "ersetzt. Rückgabe: Beilage, Formatfehler und Warnungen gegen das Modell (Clip/Zeit/Knoten).",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "version": {"type": "integer", "description": "Standard: neueste"},
              "ton": _TON, "clip": _S, "zeit_s": {"type": "number"}, "zustand": _S, "knoten": _S,
              "art": {"type": "string", "enum": list(ton.BEILAGE_ARTEN)}, "loop_id": _S, "id": _S,
              "ereignisse": {"type": "array", "items": {"type": "object"}},
              "entfernen": {"type": "array", "items": {"type": "string"}}, "nur_pruefen": {"type": "boolean"}},
             ["projekt", "bereich", "modell"]), False),
]
NAMEN = {t[0] for t in TOOLS}


def _lauf(a: dict) -> stimmen.Lauf:
    return stimmen.Lauf(max_warten_s=float(a.get("warten_s", 120) or 0))


def _text(obj) -> dict:
    return {"content": [{"type": "text", "text": obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2)}]}


def _bild(png: bytes) -> dict:
    return {"type": "image", "mimeType": "image/png", "data": base64.b64encode(png).decode()}


def aufruf(name: str, a: dict) -> dict:
    try:
        return _aufruf(name, a)
    except (stimmen.WerkzeugFehlt, stimmen.GpuBelegt, stimmen.Abgebrochen,
            geraeusche.GeraeuschFehler) as e:   # freundliche Meldung, kein Traceback
        raise ValueError(str(e)) from e


def _erzeugen(p: str, a: dict) -> dict:
    """ton_erzeugen: Objekt vorbereiten (neu oder vorhanden, auch über den Ton-Auftrag), dann synchron erzeugen."""
    from core.dienste import auftraege
    tid = a.get("ton")
    if not tid and a.get("auftrag"):
        au = auftraege.lade(p, a["auftrag"])
        if ton.ist_ton(au.get("modell")):
            tid = au["modell"]
        a = {**a, "beschreibung": a.get("beschreibung") or au.get("beschreibung") or au.get("titel", "")}
    felder = {k: a[k] for k in ("gruppe", "aktion", "bezug") if a.get(k)}
    t = geraeusche.vorbereiten(p, a.get("beschreibung", ""), a.get("prompt"), tid, a.get("name", ""), a.get("klasse"),
                               a.get("art", "sfx"), **felder)
    prompt = str(a.get("prompt") or "").strip() or geraeusche.prompt_vorschlag(a.get("beschreibung", ""))
    if a.get("auftrag"):
        auftraege.status_setzen(p, a["auftrag"], "in_arbeit", "Geräusch wird erzeugt (KI)")
    try:
        erg = geraeusche.erzeugen(p, t["id"], prompt, a.get("dauer_s"), a.get("varianten"), a.get("seed"),
                                  a.get("steps"), a.get("varianten_nr"), beschreibung=a.get("beschreibung", ""),
                                  lauf=_lauf(a))
    except Exception as e:
        if a.get("auftrag"):
            auftraege.status_setzen(p, a["auftrag"], "zurueck", f"Erzeugen ging nicht: {geraeusche.klartext(e)}")
        if isinstance(e, (stimmen.GpuBelegt, stimmen.Abgebrochen, geraeusche.GeraeuschFehler, ValueError)):
            raise
        raise ValueError(geraeusche.klartext(e)) from e
    if a.get("auftrag"):
        auftraege.status_setzen(p, a["auftrag"], "abnahme",
                                "Geräusch " + ", ".join(f"v{n}" for n in erg["versionen"]) + " zur Abnahme bereit")
    return {**erg, "schluessel": ton.schluessel(t["id"]),
            "hinweis": "Je Variante eine Version zur Abnahme (Timo hört in der App). Messwerte siehe pruefung."}


def _aufruf(name: str, a: dict) -> dict:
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
        return _text({"auftrag": auftrag, "hinweis": "Ton-Objekt und Auftrag angelegt. Geräusche/Ambiente kann die KI mit "
                      "ton_erzeugen (ton bzw. auftrag angeben) erzeugen."})
    if name == "ton_stimmen":
        return _text({"stimmen": [stimmen.kurz(x) for x in stimmen.stimmen_liste(p)],
                      "werkzeuge": stimmen.werkzeug_status(), "gpu": stimmen.gpu_belegt_grund() or "frei",
                      "regler_umwandlung": {k: {"text": v[0], "min": v[1], "max": v[2], "standard": v[3], "hilfe": v[6]}
                                            for k, v in stimmen.UMWANDLUNG_REGLER.items()}})
    if name == "ton_stimme_erfinden":
        st = stimmen.stimme_synthetisch(p, a["name"], a["beschreibung"], a.get("probetext", ""),
                                        "global" if a.get("global") else "projekt", a.get("sprache", "de"), _lauf(a))
        return _text({"stimme": stimmen.kurz(st), "hinweis": "Synthetische Stimme gespeichert (Kennzeichen „synthetisch“)."})
    if name == "ton_umwandeln":
        erg = stimmen.umwandeln(p, a["ton"], a["stimme"], a.get("version"), a.get("diffusion_steps", 25),
                                a.get("cfg_rate", 0.7), a.get("tonhoehe_hs", 0), _lauf(a))
        man = erg["manifest"]
        return _text({"version": erg["version"], "basis": man.get("basis"), "messung": man.get("messung"),
                      "pruefung": man.get("pruefung"), "umwandlung": man.get("umwandlung")})
    if name == "ton_sprechen" and (a.get("rolle") or a.get("line_ids")):
        erg = stimmen.sprechen_stapel(p, a["stimme"], a.get("rolle"), a.get("line_ids"), a.get("sprache"),
                                      bool(a.get("nur_ohne_ton")), a.get("angleichen", True), _lauf(a))
        return _text(erg)
    if name == "ton_erzeugen":
        return _text(_erzeugen(p, a))
    if name == "ton_an_clip":
        erg = ton_clip.ton_an_clip(p, a["bereich"], a["modell"], a.get("version"), a.get("ton"), a.get("clip"),
                                   a.get("zeit_s"), a.get("zustand"), a.get("knoten", ""), a.get("art", "einmal"),
                                   a.get("loop_id"), a.get("id"), a.get("ereignisse"), a.get("entfernen"),
                                   bool(a.get("nur_pruefen")))
        return _text(erg)
    if name == "ton_sprechen":
        erg = stimmen.sprechen(p, a["stimme"], a.get("text"), a.get("ton"), a.get("line_id"), a.get("sprache"),
                               a.get("angleichen", True), _lauf(a))
        man = erg["manifest"]
        return _text({"ton": erg["ton"], "version": erg["version"], "messung": man.get("messung"),
                      "pruefung": man.get("pruefung"), "tts": man.get("tts")})
    raise ValueError(f"Unbekanntes Werkzeug: {name}")
