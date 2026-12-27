#!/usr/bin/env python3
"""Knet-O-MatI MCP-Server – stdio, JSON-RPC 2.0, eine Nachricht pro Zeile (kein mcp-Paket).

Schreibt nur über core/dienste. Es gibt bewusst kein Werkzeug zum Abnehmen.
Einrichten:  claude mcp add --scope user knetomati -- python <pfad>/mcp_server.py
"""
from __future__ import annotations

import json
import os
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
Feedback: feedback_liste → feedback_holen → feedback_status(id, in_bearbeitung) → umsetzen → feedback_status(id, erledigt, antwort).
360°-Fotos: rundum_ansehen(pfad) → Ansicht wählen (rundum_ansicht_ausschneiden) → rundum_als_quelle(projekt, bereich, modell, pfad, ansicht).
Baust du einen Auftrag selbst (Weg „skript“), melde es mit auftrag_bearbeitung(projekt, auftrag_id, wer) – Timo sieht es
in der Werkstatt; bei jedem größeren Schritt erneut mit schritt, nr, von (Fortschrittsbalken); fertig=true trägt dich aus.
Nachtbetrieb: Arbeitest du länger (auch nachts), setze wach_halten(wer, bis) – sonst schaltet sich der Rechner aus, sobald
die Warteschlange leer ist. Danach wach_freigeben(wer). nachtbetrieb_status zeigt, worauf gewartet wird.
Werkstatt-Chat (Modellbau-KI): ki_anmelden(name, art) → chat_offen (Wünsche von Timo mit Bild der Stelle, offene
Rückfragen) → umsetzen → chat_schreiben(text, projekt, bezug, antwort_auf=[ids]) → chat_warten (blockiert, bis Neues kommt).
Rückfragen an Timo mit chat_schreiben(frage=true). Statuswechsel der Aufträge erscheinen automatisch im Chat.
Bewertungsrunden: Timo bewertet mehrere Modelle in einem Rutsch und bezieht sich dabei auf andere. Steht in chat_offen bzw.
chat_warten runde_laeuft=true, nicht mit dem Bauen anfangen, sondern warten, bis „🏁 Runde n abgeschlossen“ kommt. Dann
runde_lesen(projekt) → Plan zur Runde mit chat_schreiben(antwort_auf=[Abschlussnachricht]) (je Modell + „Querbezüge“) → bauen.
Rezeptbuch: Vor jedem neuen Modell rezepte_suchen(text, art) → rezept_holen(id, projekt) (Vorlage-Code, Tipps, Vorbilder).
Beim Ablegen landen die Erzeuger-Skripte als Bauplan in versionen/vN/erzeuger/ (bauplan_ablegen, bauplan_lesen).
Vor jeder Meldung „liegt zur Abnahme“: aenderungen_ablegen(projekt, bereich, modell, kurz, wuensche) – jeder Wunsch zur
Vorversion mit Status (umgesetzt|teilweise|nicht umgesetzt|Rückfrage) und Erklärung in Klartext ohne Fachbegriffe.
Gelungene, abgenommene Bauweisen: rezept_vorbild bzw. rezept_anlegen (Vorschlag, Timo gibt frei).
Auftragsstatus „vorab“: Timo hat eine Version vorab geliefert (das Spiel hat eine vorläufige Fassung), das Modell bleibt in
Arbeit. Mit vorab_wuensche=true gibt es Wünsche zum Weiterbauen (Reihenfolge: zurück → vorab mit Wünschen → freigegeben →
Eingang); ohne Wünsche nichts tun. „vorab“ setzt nur Timo in der App, du höchstens in_arbeit bzw. abnahme.
Geparkt (Feld „geparkt“ am Auftrag, in den Listen „geparkt – nicht bearbeiten“): Timo hat Auftrag bzw. Modell zur Seite
gelegt. Nie bearbeiten, nicht in Runden-Pläne aufnehmen, nicht freigeben – bis Timo es in der App zurückholt. Parken und
Zurückholen kann nur Timo."""

_S = {"type": "string"}
_MASS = {"type": "array", "items": {"type": "object", "properties": {
    "was": {"type": "string", "enum": ["hoehe", "laenge", "breite", "tiefe", "grundriss"]},
    "wert": {"type": "number"}, "wert2": {"type": ["number", "null"]},
    "einheit": {"type": "string", "enum": ["m", "cm", "mm"]},
    "art": {"type": "string", "enum": ["genau", "hoechstens", "mindestens", "bereich"]},
    "toleranz": {"type": ["number", "string"], "description": "nur für dieses Maß, z. B. 0.05, 5 oder \"5 %\""}},
    "required": ["was", "wert"]}}


_PLAETZE = {"type": "array", "items": {"type": "string"},
            "description": "Benannte Materialplätze des Modells, z. B. [\"ConcreteDark\", \"Concrete\", \"Steel\", \"Team\", \"LightWarm\"]. "
                           "Das Programm ordnet nach dem Kneten jede Fläche per Farbe einem Platz zu und legt je Platz ein benanntes Material an "
                           "(Team-Plätze sind umfärbbar markiert)."}


_TEILE = {"type": "array", "items": {"type": "object"},
          "description": "Baugruppe: Liste von Teilen. Teil = {name, art: ki|prozedural|abgetrennt|anker (leerer Knoten, anker_art), baustein (prozedural), "
                         "parameter {}, quelle {Trennregel} (abgetrennt), ersetzt {Trennregel}|[…] (KI-Fassung entfernen), "
                         "position [x,y,z] oder {von_trennung: Regelname, index, anker: mitte|unten|oben, versatz}, "
                         "drehung [rx,ry,rz] Grad, eltern, beweglich {art: scharnier|schiene|drehen, achse, punkt, grenzen}|null, "
                         "material, kollision: einfach|genau|null, extras {} (freie Knoten-extras), ursprung [x,y,z] (Knotenlage fester Teile), "
                         "verbinden (Baustein ins Eltern-Mesh), drehung_lokal ([x,y,z,w] | [rx,ry,rz] Grad | {achse, winkel_rad}: absolute "
                         "lokale Grunddrehung/Ruhepose)}. Name als Knotenpfad „A/B/C“ setzt die Eltern, „/A“ = oberste Ebene. Meter, Y oben. Siehe doku/MCP.md „Baugruppen“."}


_BEZUG = {"type": "object", "description": "Worauf sich die Nachricht bezieht: {bereich, modell, version, auftrag, markierung}. "
          "Mit modell zeigt die App oben ein klickbares Schild „modell vN“, das das Modell in 3D öffnet.",
          "properties": {"bereich": _S, "modell": _S, "version": {"type": ["integer", "string"]}, "auftrag": _S,
                         "markierung": {"type": "integer"}}}
_PROJEKT_CHAT = {"type": "string", "description": "Projekt-ID; ohne Angabe der allgemeine Chat (chat_lesen/chat_schreiben) "
                 "bzw. alle Chats (chat_offen/chat_warten)"}


_RUNDUM_PARAM = {"type": "object", "description": "Stitch-Parameter überschreiben, z. B. {\"fov\": 196, \"naht\": 4, "
                 "\"horizont\": {\"pitch\": -5, \"roll\": 2}, \"linsen\": [{}, {\"yaw\": 0.3}]} (Grad; linsen: cx, cy, radius in Pixeln)"}
_RUNDUM_ANSICHTEN = {"type": "array", "items": {"type": "object"},
                     "description": "[{yaw (Grad, + = rechts), pitch (+ = hoch), fov (waagerecht), breite, hoehe, roll, versatz (Grad: Ausschnitt nach oben schieben ohne Kippen – Senkrechte bleiben senkrecht), name}]"}


def _schema(props: dict, req: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": req}


TOOLS = [
    ("projekte", "Alle Projekte auflisten.", _schema({}, []), True),
    ("projekt_baum", "Bereiche, Modelle, Status und Versionen eines Projekts.", _schema({"projekt": _S}, ["projekt"]), True),
    ("auftraege", "Aufträge eines Projekts, optional nach Status gefiltert (eingang, freigegeben, in_arbeit, zurueck, "
     "abnahme, vorab = vorab geliefert und weiter in Arbeit – mit vorab_wuensche=true wartet Arbeit, bereitgestellt, "
     "verworfen, zusammengefuehrt). Aufträge mit Feld „geparkt“ (bearbeiten: „geparkt – nicht bearbeiten …“) hat Timo "
     "zur Seite gelegt: nicht anfassen.",
     _schema({"projekt": _S, "status": {"type": "string"}}, ["projekt"]), True),
    ("auftrag_anlegen", "Neuen Auftrag anlegen (Status eingang; Timo gibt frei).",
     _schema({"projekt": _S, "titel": _S, "bereich": _S, "modell": _S,
              "weg": {"type": "string", "enum": ["ki", "skript", "hand", "fremd"]},
              "masse": _MASS, "max_dreiecke": {"type": "integer"}, "beschreibung": _S,
              "mass_toleranz": {"type": ["number", "string"],
                                "description": "Maßtoleranz für alle Maße: Anteil 0.05, Prozent 5 oder \"5 %\" (Standard ±10 %)"},
              "absender": _S, "nacht": {"type": "boolean"}, "materialplaetze": _PLAETZE}, ["projekt", "titel"]), False),
    ("auftrag_lesen", "Einen Auftrag als JSON und Markdown lesen.",
     _schema({"projekt": _S, "auftrag": _S}, ["projekt", "auftrag"]), True),
    ("modell_info", "Modell: modell.json, Versionen, Manifest und GLB-Daten (Dreiecke, Maße in m) einer Version (Standard: neueste).",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "version": {"type": "integer"}},
             ["projekt", "bereich", "modell"]), True),
    ("lieferungen", "Bereitgestellte (abgenommene, eingefrorene) Lieferungen eines Projekts.",
     _schema({"projekt": _S}, ["projekt"]), True),
    ("spiel_verbindung", "Wie das Projekt mit seinem Spiel verbunden ist: art (session = eigene Spiel-Session holt ZIP-Pakete "
     "aus lieferungen/ ab und wird per Nachricht an adresse informiert; ordner = Spielordner nur lesen; keine), verbunden, "
     "name, adresse, lieferung, lieferordner, text. Knet-O-MatI schreibt nie ins Spiel.",
     _schema({"projekt": _S}, ["projekt"]), True),
    ("kneten", "Bild zu 3D: legt Modell und freigegebenen KI-Auftrag an (Projekt Standard „Schnelltests“, Bereich „Allgemein“).",
     _schema({"bild": _S, "anweisung": _S, "projekt": _S,
              "qualitaet": {"type": "string", "description": "schnell (512, Entwurf) oder gut (1024, Standard)"},
              "max_dreiecke": {"type": "integer"},
              "masse": {"type": "array", "description": "Maße: [{was: hoehe|breite|tiefe|laenge|grundriss, wert, wert2, "
                        "einheit: m|cm|mm, art: genau|hoechstens|mindestens|bereich}]", "items": {"type": "object"}},
              "materialplaetze": _PLAETZE, "teile": _TEILE},
             ["bild"]), False),
    ("baugruppen_wissen", "Wann ein Modell in Teile zerlegt wird: allgemeine Regeln und passende Modellarten (Fahrzeug, "
     "Industrieanlage, …) mit prozeduralen Bausteinen, abzutrennenden beweglichen Teilen und Standard-Bewegungen.",
     _schema({"text": {"type": "string", "description": "Titel/Beschreibung/Anweisung des Modells"}, "projekt": _S,
              "modellart": _S}, []), True),
    ("baugruppe_bauen", "Aus einer Version (KI-Form) und einer Teileliste eine neue Version als Baugruppe bauen: Teile "
     "abtrennen oder KI-Fassungen entfernen, prozedurale Bausteine bauen, alles zu einer GLB mit benannten Knoten, "
     "Gelenken und extras zusammensetzen. Läuft in Blender (keine GPU), dauert etwa eine Minute. Danach version_bewerten.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S,
              "quell_version": {"type": "integer", "description": "Version mit der KI-Form (Standard: neueste)"},
              "teile": _TEILE,
              "clips": {"type": "array", "items": {"type": "object"},
                        "description": "Drehspuren als glTF-Animationen: [{name, dauer (s), fps, schleife, spuren: "
                                       "[{teil, achse [x,y,z], werte: [[t, winkel_rad], …], absolut (bool: Winkel = ganze lokale "
                                       "Drehung statt zusätzlich zur Grunddrehung)}]}]"},
              "export": {"type": "object",
                         "description": "Exportoptionen (überschreiben Projekt-/Bereichsregeln [baugruppen]): wurzel (bool), "
                                        "gelenke: eigener_knoten|im_teil, kollision (bool), szene_extras {}, max_dreiecke "
                                        "(Budget ganzes Modell), max_surfaces (Prüfung), grenzschutz (bool), "
                                        "ausrichtung {drehung, versatz}"},
              "nur_pruefen": {"type": "boolean", "description": "nur die Spec prüfen und normalisiert zurückgeben"}},
             ["projekt", "bereich", "modell", "teile"]), False),
    ("modell_lesen", "Alles zur Vorbereitung eines Modells: Einstellungen, Anweisung, Quellen mit Pfaden und Bild-Markierungen, "
     "Versionen mit Manifest und 3D-Markierungen (Wünsche; allgemein: true = ohne Stelle, dann ohne punkt), Vorschau-PNGs; liefert Eingabebild und letzte Vorschau als Bild mit.",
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
    ("aenderungen_ablegen", "Änderungsbericht „Was ist neu in vN“ (Pflicht vor der Meldung zur Abnahme): kurz (1–2 Sätze), "
     "je Wunsch der Vorversion status umgesetzt|teilweise|nicht umgesetzt|Rückfrage und umsetzung – in Timos Sprache, ohne "
     "Fachbegriffe, Dateinamen oder Code. Ohne kurz bzw. mit nur_vorlage=true: liefert nur die vorbelegten Wünsche "
     "(wunsch_id, markierung, text) und einen vorhandenen Bericht. Ersetzt einen vorhandenen Bericht.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S,
              "version": {"type": "integer", "description": "Version mit dem Bericht (Standard: neueste)"},
              "kurz": {"type": "string", "description": "1–2 Sätze, was neu ist"},
              "wuensche": {"type": "array", "items": {"type": "object", "properties": {
                  "wunsch_id": _S, "markierung": {"type": "integer"},
                  "status": {"type": "string", "enum": ["umgesetzt", "teilweise", "nicht umgesetzt", "Rückfrage"]},
                  "umsetzung": {"type": "string", "description": "wie es gemacht wurde, Klartext"},
                  "text": {"type": "string", "description": "nur für Wünsche, die nicht vorbelegt sind"},
                  "bild": {"type": "string", "description": "optional: Pfad zu einem Vorher/Nachher-Bild"}}}},
              "sonstiges": {"type": ["array", "string"], "items": _S, "description": "Änderungen, die Timo nicht gewünscht hat"},
              "offen": {"type": ["array", "string"], "items": _S, "description": "was offen bleibt"},
              "quell_version": {"type": "integer", "description": "Vorversion der Wünsche (Standard: nächstältere)"},
              "nur_vorlage": {"type": "boolean"}},
             ["projekt", "bereich", "modell"]), False),
    ("rundum_ansehen", "360°-Foto ansehen (Equirect 2:1, Doppel-Fischauge oder .insp): Format, Stitch-Parameter "
     "(Doppel-Fischauge wird automatisch entzerrt, Naht und Horizont geschätzt), Equirect-Vorschau, 8 Ansichten "
     "rundherum und Fassaden-Vorschläge (yaw/pitch/fov) als Bilder.",
     _schema({"pfad": _S, "parameter": _RUNDUM_PARAM, "neu": {"type": "boolean", "description": "Stitch neu schätzen statt gespeicherte Werte"}},
             ["pfad"]), True),
    ("rundum_ansicht_ausschneiden", "Perspektivische Einzelbilder aus einem 360°-Foto schneiden (ohne Modell; Ablage im "
     "Werkstatt-Zwischenspeicher). ansichten = [{yaw, pitch, fov, breite, hoehe}] oder vorschlag rundherum|fassade.",
     _schema({"pfad": _S, "ansichten": _RUNDUM_ANSICHTEN, "vorschlag": {"type": "string", "enum": ["rundherum", "fassade"]},
              "parameter": _RUNDUM_PARAM}, ["pfad"]), True),
    ("rundum_als_quelle", "Eine Ansicht aus einem 360°-Foto ausschneiden und als Quelle (ki_eingabe, Lizenz eigen, "
     "Herkunft eigene Aufnahme, Ausschnitt- und Stitch-Parameter) ins Modell übernehmen; legt das Equirect einmal als "
     "Referenz mit ab. Ohne ansicht: bester Fassaden-Vorschlag.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "pfad": _S,
              "ansicht": {"type": "object", "description": "{yaw, pitch, fov, breite, hoehe, roll, versatz} in Grad/Pixeln"},
              "vorschlag": {"type": "string", "enum": ["fassade", "rundherum"]},
              "als_eingabe": {"type": "boolean", "description": "als aktuelle KI-Eingabe setzen (Standard ja)"},
              "parameter": _RUNDUM_PARAM, "notiz": _S},
             ["projekt", "bereich", "modell", "pfad"]), False),
    ("feedback_liste", "Feedback der Nutzer auflisten.", _schema({"status": {"type": "string"}}, []), True),
    ("feedback_holen", "Ein Feedback mit Text, Protokoll und Bildschirmfoto holen.",
     _schema({"id": _S}, ["id"]), True),
    ("feedback_status", "Feedback-Status setzen (neu|in_bearbeitung|erledigt) mit kurzer Antwort.",
     _schema({"id": _S, "status": {"type": "string", "enum": ["neu", "in_bearbeitung", "erledigt"]},
              "antwort": _S}, ["id", "status"]), False),
    ("freilauf_pruefen", "Freilauf eines Gelenkteils prüfen: das Teil (Knoten samt Kindern) wird schrittweise um eine Achse "
     "gedreht, je Stellung werden kleinster Abstand und Flächendurchdringungen zu festen Teilen gemessen (z. B. Turm über "
     "Deck, gelenktes Rad im Radkasten). Nur lesen, keine GPU.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "version": {"type": "integer", "description": "Standard: neueste"},
              "beweglich": {"type": ["string", "array"], "items": {"type": "string"},
                            "description": "Knotenpfad(e) des Drehteils, z. B. \"Turret\" oder \"Axle_F/Steer_FL\""},
              "achse": {"type": "array", "items": {"type": "number"}, "description": "Drehachse [x,y,z] (Dateiachsen, Y oben)"},
              "punkt": {"type": "array", "items": {"type": "number"}, "description": "Drehpunkt; Standard: Lage des Knotens"},
              "von": {"type": "number", "description": "Startwinkel in Grad (Standard 0)"},
              "bis": {"type": "number", "description": "Endwinkel in Grad (Standard 360)"},
              "schritt": {"type": "number", "description": "Schrittweite in Grad (Standard 10)"},
              "fest": {"type": "array", "items": {"type": "string"}, "description": "Gegenteile; Standard: alle anderen Netze"},
              "ohne": {"type": "array", "items": {"type": "string"}, "description": "Knoten, die ganz ausgelassen werden"},
              "luft": {"type": "number", "description": "geforderter Mindestabstand in m (Standard 0)"},
              "grenze": {"type": "number", "description": "Abstände bis zu diesem Wert genau messen (Standard 0,5 m)"}},
             ["projekt", "bereich", "modell", "beweglich", "achse"]), True),
    ("gelenke_lesen", "Gelenke und Animationen eines Modells: je Gelenk Name, bewegter Knoten, Art (drehen, scharnier, schiene, "
     "knochen), Achse, Drehpunkt, Grenzen (Grad bzw. m; null = frei), Elternteil und Elterngelenk, abhängige Grenzen; dazu "
     "die Clips (Name, Dauer). Quellen: GLB-extras, teile.json, Skelett. Nur lesen.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "version": {"type": "integer", "description": "Standard: neueste"}},
             ["projekt", "bereich", "modell"]), True),
    ("bewegung_pruefen", "Durchdringung beim Bewegen prüfen: entweder ein Gelenk über seinen Bereich (Grenzen, sonst ganze "
     "Drehung) oder einen Animations-Clip Bild für Bild. Gemessen wird gegen alle anderen sichtbaren Teile; Teile, die sich "
     "schon in der Grundstellung berühren (Gelenkverbindung), zählen nicht. Ergebnis: kleinster Abstand, Stellungen/Bilder "
     "mit Schnitt, betroffene Teile mit Ort. Nicht für Figuren mit Skin. Nur lesen, keine GPU.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "version": {"type": "integer", "description": "Standard: neueste"},
              "gelenk": {"type": "string", "description": "Name des Gelenks (siehe gelenke_lesen)"},
              "clip": {"type": "string", "description": "Name des Clips (statt gelenk)"},
              "stellung": {"type": "object", "description": "andere Gelenke vorher stellen, z. B. {\"Turret\": 180} (Grad bzw. m)"},
              "schritt": {"type": "number", "description": "Schrittweite (Standard: Bereich/24)"},
              "bilder": {"type": "integer", "description": "Clip: Zahl der Bilder (Standard 24)"},
              "luft": {"type": "number", "description": "geforderter Mindestabstand in m (Standard 0)"}},
             ["projekt", "bereich", "modell"]), True),
    ("auftrag_bearbeitung", "Melden, dass diese KI-Sitzung gerade an einem Auftrag baut, und wie weit sie ist (Feld „bearbeitung“ "
     "= wer, seit, bis, schritt, nr, von, prozent). Timo sieht es mit Fortschrittsbalken in der Fußzeile, auf der Auftragstafel "
     "und im Auftrags-Kopf („Wird gerade von einer KI-Sitzung gebaut“). Beim Start und bei jedem größeren Schritt erneut aufrufen "
     "(z. B. schritt=„Dach bauen“, nr=3, von=6) – ohne Meldung über 20 min zeigt die App „keine Meldung seit 20 min“. "
     "Ändert den Status nicht. Mit fertig=true wieder austragen.",
     _schema({"projekt": _S, "auftrag_id": _S, "wer": {"type": "string", "description": "Kurzer Name der Sitzung, z. B. „FZ6“"},
              "bis": {"type": ["string", "number", "null"], "description": "ISO-Zeit oder Minuten; null = höchstens 12 h ab der letzten Meldung"},
              "schritt": {"type": "string", "description": "Aktueller Schritt in Timos Sprache, z. B. „Dach bauen“, „Prüfbilder rendern“"},
              "nr": {"type": "integer", "description": "Nummer des Schritts (ab 1), z. B. 3"},
              "von": {"type": "integer", "description": "Zahl der Schritte insgesamt, z. B. 6"},
              "prozent": {"type": "number", "description": "Fortschritt 0–100, wenn bekannt (sonst aus nr/von bzw. unbestimmter Balken)"},
              "fertig": {"type": "boolean"}}, ["projekt", "auftrag_id"]), False),
    ("wach_halten", "Wach-Sperre setzen: „ich arbeite noch“ – der Nachtbetrieb schaltet den Rechner nicht aus, solange sie gilt. "
     "Gilt bis „bis“ (ISO-Zeit oder Minuten ab jetzt), ohne „bis“ höchstens 12 h, und nur solange diese KI-Sitzung "
     "(MCP-Server) läuft. Danach wach_freigeben(wer).",
     _schema({"wer": {"type": "string", "description": "Kurzer Name der Sitzung/des Workers, z. B. „FZ6“"},
              "bis": {"type": ["string", "number", "null"], "description": "ISO-Zeit (z. B. 2026-12-25T06:00) oder Minuten; null = offen"}},
             ["wer"]), False),
    ("wach_freigeben", "Eigene Wach-Sperre wieder lösen (Arbeit fertig).", _schema({"wer": _S}, ["wer"]), False),
    ("ki_anmelden", "Als Modellbau-KI anmelden (Herzschlag). Timo sieht in der App „🟢 <name> verbunden – zuletzt aktiv vor …“. "
     "Jeder weitere Aufruf hält die Anmeldung frisch; chat_warten ebenso. Liefert die Zahl offener Nachrichten.",
     _schema({"name": {"type": "string", "description": "Anzeigename, z. B. „Claude Code (Modellbau)“"},
              "art": {"type": "string", "enum": ["claude-code", "codex", "sonstige"]}}, ["name"]), False),
    ("chat_lesen", "Werkstatt-Chat lesen (wie ein Messenger: Timo, KI, Spiel, System). Ergebnis: Nachrichten mit nr, id, zeit, von, "
     "name, text, bezug, bilder_pfade, antwort_auf, frage; dazu letzte_nr als Lesezeiger für „seit“.",
     _schema({"projekt": _PROJEKT_CHAT, "seit": {"type": ["integer", "string"], "description": "nur Nachrichten mit nr > seit (oder ISO-Zeit)"},
              "modell": _S, "bereich": _S, "auftrag": _S,
              "von": {"type": "string", "enum": ["timo", "ki", "spiel", "system", "planer"]},
              "grenze": {"type": "integer", "description": "nur die letzten n (Standard 50)"},
              "bilder": {"type": "boolean", "description": "Bilder der Nachrichten mitschicken (höchstens 6)"}}, []), True),
    ("chat_schreiben", "Nachricht in den Werkstatt-Chat schreiben (als KI). antwort_auf = IDs der Nachrichten, die damit beantwortet "
     "sind (dann zählen sie in chat_offen nicht mehr; die Antwort landet automatisch im selben Gespräch); frage=true markiert eine Rückfrage an Timo. Bilder als Dateipfade "
     "(werden verkleinert in den Chat kopiert).",
     _schema({"projekt": _PROJEKT_CHAT, "text": _S, "bezug": _BEZUG,
              "bilder": {"type": "array", "items": {"type": "string"}},
              "antwort_auf": {"type": "array", "items": {"type": "string"}},
              "frage": {"type": "boolean"},
              "von": {"type": "string", "enum": ["ki", "spiel"], "description": "Standard ki"}}, ["text"]), False),
    ("chat_offen", "Was wartet: Timo-Nachrichten ohne Antwort (an_ki – z. B. Wünsche aus „Nachbessern“ mit Bild der Stelle, "
     "Kategorie und Pose; dazu Hinweise des Planers, von: planer, die ebenso per antwort_auf beantwortet werden) und eigene Rückfragen, die Timo noch nicht beantwortet hat (fragen_an_timo). Ohne projekt: alle "
     "Chats. Beantwortet ist ein Wunsch durch chat_schreiben(antwort_auf=[id]) oder markierung_erledigt. Vorbild-Bilder von "
     "Timo (vorbilder_pfade, bilder_info[].vorbild=true) sind Gestaltungsvorgaben: daran orientieren, nie als Textur übernehmen. "
     "gespraech_art=frage (❓ Frage/Diskussion aus dem schwebenden Chat): nur antworten, nichts bauen – erst bei "
     "gespraech_art=umsetzen („🛠 so umsetzen“). anhaenge = Kontext, den Timo hineingezogen hat (Modell, Version, Auftrag, "
     "Rezept, Bild, Datei, Wunsch). Nachrichten an den Planer (an=planer) kommen hier nie.",
     _schema({"projekt": _PROJEKT_CHAT, "bilder": {"type": "boolean", "description": "Bilder mitschicken (Standard ja, höchstens 6)"}}, []), True),
    ("chat_warten", "Blockiert, bis im Chat etwas Neues steht (nicht von der KI selbst) oder der Timeout um ist – ohne "
     "Dauerabfrage. Rückgabe: neu (Nachrichten mit projekt), stand ({projekt: nr} für den nächsten Aufruf als seit), timeout.",
     _schema({"projekt": _PROJEKT_CHAT,
              "timeout": {"type": "number", "description": "Sekunden (Standard 50, höchstens 900; Codex: tool_timeout_sec beachten)"},
              "seit": {"type": "object", "description": "Lesezeiger {projekt-ID oder \"\" für allgemein: nr} aus dem letzten stand"}}, []), True),
    ("runde_lesen", "Bewertungsrunde lesen (Standard: die letzte): alle Urteile (zurück an die KI, neu kneten, Farben, "
     "abgenommen, verworfen) und Wünsche über alle Modelle – Text, Kategorie, Markierung mit Bild, Modell, Version, Auftrag –, "
     "dazu erkannte Querbezüge (andere Modelle, die Timo im Text nennt, auch „wie beim Kleinwagen“) und die letzten "
     "Chat-Nachrichten dieser Modelle (bezugs_chats). laeuft=true: Runde noch offen, warten. Danach den Plan zur Runde als "
     "chat_schreiben(antwort_auf=[abschluss_nachricht]) schreiben und auf Timos „✓ passt, los“ warten: plan.darf_starten "
     "sagt, ob du bauen darfst (bestätigt, oder 10 min nach dem Plan ohne Rückmeldung; bei Rückfrage im Plan erst nach "
     "seiner Antwort), plan.frist bis wann du wartest.",
     _schema({"projekt": _S, "runde": {"type": "integer", "description": "Rundennummer (Standard: die letzte)"},
              "bilder": {"type": "boolean", "description": "Bilder der Wünsche mitschicken (Standard ja, höchstens 8)"}},
             ["projekt"]), True),
    ("nachtbetrieb_status", "Nachtbetrieb: an/aus, worauf gewartet wird (Jobs, Freigaben, Wach-Sperren mit gilt/grund), "
     "Bilanz der Nacht und letzte Prüfung der App.", _schema({}, []), True),
]


# --- Schadenszustände (SC1): eigener Block, damit Zusammenführungen mit anderen Werkzeug-Änderungen leicht bleiben ---
_SCHADEN_SPEC = {"type": "object", "description": "Schadens-Spezifikation (planung/technik/schaden.md): {zustaende: "
                 "[{name: beschaedigt|eingedrueckt|umgeknickt|platt|zerbrochen, seed, operationen: [{art: stauchen|"
                 "umknicken|eindruecken|zerbrechen, …}]}], basis (Basisknoten), budget {lod0, lod1, lod2} je Zustand, "
                 "bruchkante {art: auto|vertexfarbe|material|keine, farbe, material}, zerstoert_zustand, uebergaenge}"}
TOOLS += [
    ("schaden_erzeugen", "Schadenszustände (platt, eingedrückt, umgeknickt, zerbrochen, beschädigt) als neue Version "
     "bauen: nimmt modell.glb und modell_lod*.glb der Quellversion, hängt je Zustand einen ausgeblendeten Knoten "
     "<basis>_<zustand> an (Bruchstücke als Kinder), schreibt beilagen/zustaende.json und Vorschaubilder je Zustand. "
     "Läuft in Blender (keine GPU außer für die Vorschau). Danach zustaende_pruefen bzw. version_bewerten.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "spec": _SCHADEN_SPEC,
              "quell_version": {"type": "integer", "description": "Standard: neueste"}},
             ["projekt", "bereich", "modell", "spec"]), False),
    ("zustaende_pruefen", "Schadenszustände einer Version prüfen (Format: Knoten/extras/Sichtbarkeit, Ursprung, Budget je "
     "Zustand und Stufe, Unterkante, Bruchstücke am Boden ohne Durchdringung, Wachsen gegenüber intakt, zustaende.json), "
     "dazu Zustände nach Kennzeichen im Modell (extras damage_only/build_only/phase_*/state_only, Knoten Damage/Destroyed) "
     "mit Dreiecken und Hülle je Zustand. "
     "beilage_schreiben=true schreibt beilagen/zustaende.json neu. Sonst nur lesen.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "version": {"type": "integer", "description": "Standard: neueste"},
              "budget": {"type": "object", "description": "{lod0: n, lod1: n} – überschreibt das Budget aus dem Manifest"},
              "beilage_schreiben": {"type": "boolean"}}, ["projekt", "bereich", "modell"]), False),
]


def _budget_zustaende(a: dict, n) -> dict | None:
    """``max_dreiecke_zustaende`` aus dem Auftrag der Version (sonst dem führenden Auftrag des Modells)."""
    from core.dienste import auftraege, projekte, versionen
    try:
        man = versionen.manifest_lesen(projekte.version_pfad(a["projekt"], a["bereich"], a["modell"], n))
    except (OSError, ValueError):
        man = None
    try:
        aid = auftraege.auftrag_der_version(a["projekt"], a["modell"], n, man)
        au = auftraege.fuehrender(a["projekt"], a["bereich"], a["modell"], aid)
    except Exception:  # noqa: BLE001 – ohne Auftrag gilt das LOD0-Budget für jeden Zustand
        return None
    return (au or {}).get("max_dreiecke_zustaende") or None


def _schaden(name: str, a: dict) -> dict:
    from core.dienste import projekte, schaden
    if name == "schaden_erzeugen":
        return _text(schaden.erzeugen(a["projekt"], a["bereich"], a["modell"], a["spec"], a.get("quell_version")))
    vs = projekte.versionen_liste(projekte.modell_pfad(a["projekt"], a["bereich"], a["modell"]))
    n = a.get("version", vs[-1] if vs else None)
    if n is None:
        raise ValueError("Das Modell hat noch keine Version")
    vd = projekte.version_pfad(a["projekt"], a["bereich"], a["modell"], n)
    if a.get("beilage_schreiben"):
        schaden.beilage_schreiben(vd)
    from core.dienste import kennzeichen
    kz = {}                                            # Zustände nach Kennzeichen im Modell (damage_only, Destroyed …)
    for stufe, f in schaden.lod_dateien(vd).items():
        if kennzeichen.hat_kennzeichen(f):
            d = kennzeichen.zustaende(f)
            kz[stufe] = {"hinweise": d["hinweise"], "zustaende": [
                {k: z.get(k) for k in ("id", "name", "dreiecke", "masse", "verbergen")} for z in [d["standard"]] + d["zustaende"]]}
    erg = {"version": n, "zustaende": schaden.lesen(vd / "modell.glb"), **schaden.version_pruefen(vd, a.get("budget"))}
    if kz:
        erg["kennzeichen"] = kz
        # PF2: aufgelöstes LOD0-Budget (Aufruf > Manifest > Auftrag max_dreiecke > projekt.toml, siehe
        # schaden.budget_der_version) und wie die Prüfliste je Zustand auftrag.max_dreiecke_zustaende
        lod0 = ((erg.get("budget") or {}).get("je_stufe") or {}).get("lod0")
        erg["kennzeichen_pruefung"] = kennzeichen.pruefpunkte(vd, lod0, _budget_zustaende(a, n))
    return _text(erg)
# --- Ende Schadenszustände ---------------------------------------------------------------------------------------------


# --- Lieferpakete (PK1): eigener Block, damit Zusammenführungen mit anderen Werkzeug-Änderungen leicht bleiben ---------
_PAKET_AUSWAHL = {"description": "\"alle\" = alle bereitgestellten Lieferungen, neueste Version je Modell; \"alle_versionen\"; "
                  "oder Liste aus \"<modell>_v<n>\" bzw. {modell, version, projekt?}",
                  "anyOf": [{"type": "string"}, {"type": "array", "items": {"anyOf": [{"type": "string"}, {"type": "object"}]}}]}
TOOLS += [
    ("paket_bauen", "Lieferpaket als ZIP bauen: lieferungen/<modell>_v<n>.zip mit paket.json (Dateiliste mit Art, Größe, "
     "sha256; Detailstufen, Varianten, Beilagen mit Schema, Zustände, Lizenz/Credits). Deterministisch: gleicher Inhalt = "
     "gleiche Prüfsumme. Nur für bereitgestellte Lieferungen (siehe lieferungen). Ohne version: Paketliste des Projekts.",
     _schema({"projekt": _S, "modell": _S, "version": {"type": "integer"}}, ["projekt"]), False),
    ("pakete_exportieren", "Lieferpakete in einen Ordner exportieren: einzeln (je ein ZIP) oder sammel=true als ein Sammel-ZIP "
     "mit Unterordnern und Gesamt-paket.json.",
     _schema({"projekt": _S, "auswahl": _PAKET_AUSWAHL, "ziel_ordner": _S, "sammel": {"type": "boolean"},
              "name": {"type": "string", "description": "Dateiname des Sammel-ZIPs (ohne .zip)"}},
             ["projekt", "auswahl", "ziel_ordner"]), False),
    ("paket_pruefen", "Ein Paket- oder Sammel-ZIP prüfen: paket.json, Vollständigkeit, Größen und sha256 jeder Datei, "
     "pruefsummen.sha256. Nur lesen.",
     _schema({"zip": {"type": "string", "description": "Pfad zur ZIP-Datei oder Name im lieferungen-Ordner (dann mit projekt)"},
              "projekt": _S}, ["zip"]), True),
]


def _pakete(name: str, a: dict) -> dict:
    from core.dienste import pakete, projekte
    if name == "paket_bauen":
        if a.get("modell") and a.get("version") is not None:
            z = pakete.paket_bauen(a["projekt"], a["modell"], a["version"])
            return _text({"paket": z.name, "groesse": z.stat().st_size, "pfad": str(z)})
        return _text(pakete.liste(a["projekt"]))
    if name == "pakete_exportieren":
        return _text(pakete.pakete_exportieren(a["auswahl"], a["ziel_ordner"], projekt=a["projekt"],
                                               sammel=bool(a.get("sammel")), name=a.get("name")))
    z = Path(a["zip"]).expanduser()
    if not z.is_absolute() and a.get("projekt"):
        z = projekte.projekt_pfad(a["projekt"]) / "lieferungen" / z
    return _text(pakete.paket_pruefen(z))
# --- Ende Lieferpakete -------------------------------------------------------------------------------------------------


# --- Grundriss-Beilage (GR1): eigener Block ----------------------------------------------------------------------------
TOOLS += [
    ("grundriss_pruefen", "Grundriss-Beilage eines Gebäudes (beilagen/grundriss.json, Format 1: geschosse mit waende, "
     "oeffnungen, raeume, treppen; dach) gegen das GLB prüfen: Schema, Öffnungen im Lichtmaß frei (mit gemessenem "
     "Lichtmaß), Knoten beweglicher Türen mit Clip/Gelenk, Wände auf Geometrie, Räume begehbar (Boden, lichte Höhe, "
     "Mitte frei), Treppenenden auf Geschossböden, Dach sichtbar. Liefert Prüfpunkte, Einzelergebnisse und eine "
     "Draufsicht (PNG). grundriss = eigener Entwurf statt der Beilage; speichern=true schreibt ihn nach "
     "beilagen/grundriss.json und die Draufsicht nach vorschau/grundriss.png. Doku: planung/technik/grundriss.md.",
     _schema({"projekt": _S, "bereich": _S, "modell": _S, "version": {"type": "integer", "description": "Standard: neueste"},
              "grundriss": {"type": "object", "description": "Grundriss Format 1 (sonst beilagen/grundriss.json)"},
              "speichern": {"type": "boolean"}, "draufsicht": {"type": "boolean", "description": "Standard: true"}},
             ["projekt", "bereich", "modell"]), False),
]


def _grundriss(a: dict) -> dict:
    import base64
    from core.dienste import grundriss, projekte
    vs = projekte.versionen_liste(projekte.modell_pfad(a["projekt"], a["bereich"], a["modell"]))
    n = a.get("version", vs[-1] if vs else None)
    if n is None:
        raise ValueError("Das Modell hat noch keine Version")
    vd = projekte.version_pfad(a["projekt"], a["bereich"], a["modell"], n)
    daten = a.get("grundriss") or grundriss.lesen(vd)
    if not (vd / "modell.glb").is_file():
        raise FileNotFoundError("modell.glb fehlt")
    erg = grundriss.pruefen(vd / "modell.glb", daten)
    if a.get("speichern"):
        erg["gespeichert"] = str(grundriss.schreiben(vd, daten))
    antwort = _text({"version": n, **erg})
    if a.get("draufsicht", True) and erg["schema"]["ok"] is not False:
        png = grundriss.draufsicht(daten, erg, vd / "vorschau" / "grundriss.png" if a.get("speichern") else None)
        antwort["content"].append({"type": "image", "mimeType": "image/png", "data": base64.b64encode(png).decode()})
    return antwort
# --- Ende Grundriss ----------------------------------------------------------------------------------------------------


# --- Ton kneten (AU1): Werkzeuge in core/dienste/ton_mcp.py --------------------------------------------------------------
from core.dienste import ton_mcp as _ton_mcp  # noqa: E402
TOOLS += _ton_mcp.TOOLS
# --- Ende Ton ----------------------------------------------------------------------------------------------------------


# --- Rezeptbuch und Bauplan (WB1): Werkzeuge in core/dienste/rezepte_mcp.py -----------------------------------------------
from core.dienste import rezepte_mcp as _rezepte_mcp  # noqa: E402
TOOLS += _rezepte_mcp.TOOLS
# --- Ende Rezeptbuch ---------------------------------------------------------------------------------------------------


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
            baum = projekte.baum(a["projekt"])
            gp = auftraege.geparkte_modelle(a["projekt"])          # PK1: geparkte Modelle deutlich markieren
            for b in baum.get("bereiche", []):
                for m in b.get("modelle", []):
                    if auftraege.modell_geparkt(a["projekt"], b["id"], m["id"], gp):
                        m["geparkt"] = auftraege.GEPARKT_HINWEIS
            return _text(baum)
        if name == "auftraege":
            return _text([dict(x, bearbeiten=auftraege.GEPARKT_HINWEIS) if auftraege.ist_geparkt(x) else x
                          for x in auftraege.liste(a["projekt"], a.get("status"))])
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
        if name == "spiel_verbindung":
            return _text(projekte.spiel_verbindung(a["projekt"]))
        if name == "kneten":
            from core.dienste import schnell
            return _text(schnell.schnell_auftrag(a["bild"], a.get("anweisung", ""),
                                                 a.get("projekt") or "Schnelltests", a.get("qualitaet"),
                                                 a.get("max_dreiecke"), a.get("masse"), a.get("materialplaetze"),
                                                 a.get("teile")))
        if name == "baugruppen_wissen":
            from core.dienste import baugruppen
            return _text(baugruppen.vorschlag(a.get("text", ""), a.get("projekt"), a.get("modellart")))
        if name == "baugruppe_bauen":
            from core.dienste import baugruppen
            spec = ({"teile": a["teile"], "clips": a.get("clips") or [], "export": a.get("export") or {}}
                    if (a.get("clips") or a.get("export")) else a["teile"])
            if a.get("nur_pruefen"):
                s = baugruppen.spec_normalisieren(spec)
                return _text({**s, "trennregeln": baugruppen.trennregeln(s["teile"])})
            erg = baugruppen.baugruppe_bauen(a["projekt"], a["bereich"], a["modell"], a.get("quell_version"), spec)
            vd = projekte.version_pfad(a["projekt"], a["bereich"], a["modell"], erg["version"])
            erg["pruefliste"] = versionen.pruefliste(a["projekt"], None, vd)
            return _text(erg)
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
            _nicht_geparkt(a["projekt"], a["auftrag_id"])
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
        if name == "aenderungen_ablegen":   # AE1
            from core.dienste import aenderungen
            md = projekte.modell_pfad(a["projekt"], a["bereich"], a["modell"])
            vs = projekte.versionen_liste(md)
            n = a.get("version", vs[-1] if vs else None)
            if n is None:
                raise ValueError("Das Modell hat noch keine Version")
            vd = projekte.version_pfad(a["projekt"], a["bereich"], a["modell"], n)
            if a.get("nur_vorlage") or not str(a.get("kurz") or "").strip():
                q = a.get("quell_version") or aenderungen.quell_version(vd)
                return _text({"version": n, "quell_version": q, "wuensche": aenderungen.wuensche_vorbelegen(vd, q),
                              "bericht": aenderungen.lesen(vd),
                              "hinweis": "Zum Ablegen kurz und je Wunsch status + umsetzung angeben (Klartext ohne Fachbegriffe)."})
            erg = aenderungen.ablegen(vd, a["kurz"], a.get("wuensche"), a.get("sonstiges"), a.get("offen"),
                                      quell=a.get("quell_version"), wer=_KI.get("name") or "ki")
            return _text({"version": n, **erg})
        if name == "freilauf_pruefen":
            from core.dienste import freilauf
            md = projekte.modell_pfad(a["projekt"], a["bereich"], a["modell"])
            vs = projekte.versionen_liste(md)
            n = a.get("version", vs[-1] if vs else None)
            if n is None:
                raise ValueError("Das Modell hat noch keine Version")
            g = projekte.version_pfad(a["projekt"], a["bereich"], a["modell"], n) / "modell.glb"
            if not g.is_file():
                raise FileNotFoundError(f"Version {n} hat keine modell.glb")
            erg = freilauf.glb_freilauf(g, a["beweglich"], a["achse"], a.get("punkt"), float(a.get("von", 0)),
                                        float(a.get("bis", 360)), float(a.get("schritt", 10)), a.get("fest"),
                                        a.get("ohne"), float(a.get("grenze", 0.5)), float(a.get("luft", 0)))
            return _text({"version": n, **erg})
        if name in ("gelenke_lesen", "bewegung_pruefen"):
            from core.dienste import gelenke
            md = projekte.modell_pfad(a["projekt"], a["bereich"], a["modell"])
            vs = projekte.versionen_liste(md)
            n = a.get("version", vs[-1] if vs else None)
            if n is None:
                raise ValueError("Das Modell hat noch keine Version")
            g = projekte.version_pfad(a["projekt"], a["bereich"], a["modell"], n) / "modell.glb"
            if not g.is_file():
                raise FileNotFoundError(f"Version {n} hat keine modell.glb")
            if name == "gelenke_lesen":
                return _text({"version": n, **gelenke.lesen(g)})
            if a.get("clip"):
                return _text({"version": n, **gelenke.clip_pruefen(g, a["clip"], int(a.get("bilder", 24)),
                                                                   float(a.get("luft", 0)))})
            if not a.get("gelenk"):
                raise ValueError("gelenk oder clip angeben")
            return _text({"version": n, **gelenke.gelenk_pruefen(g, a["gelenk"], a.get("schritt"), float(a.get("luft", 0)),
                                                                 stellung=a.get("stellung"))})
        if name.startswith("rundum_"):
            return _rundum(name, a)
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
        if name == "auftrag_bearbeitung":
            if a.get("fertig"):
                return _text(auftraege.bearbeitung_beenden(a["projekt"], a["auftrag_id"]))
            _nicht_geparkt(a["projekt"], a["auftrag_id"])
            return _text(auftraege.bearbeitung_setzen(a["projekt"], a["auftrag_id"], a.get("wer", ""), a.get("bis"),
                                                      schritt=a.get("schritt"), nr=a.get("nr"), von=a.get("von"),
                                                      prozent=a.get("prozent")))
        if name == "ki_anmelden" or name.startswith("chat_") or name == "runde_lesen":
            return _chat(name, a)
        if name in ("wach_halten", "wach_freigeben", "nachtbetrieb_status"):
            from core.dienste import nachtbetrieb
            if name == "wach_halten":           # pid dieses Servers: endet die KI-Sitzung, gilt die Sperre nicht mehr
                return _text(nachtbetrieb.wach_halten(a["wer"], a.get("bis"), pid=os.getpid()))
            if name == "wach_freigeben":
                return _text({"wer": a["wer"], "freigegeben": nachtbetrieb.wach_freigeben(a["wer"])})
            return _text(nachtbetrieb.status())
        if name in ("schaden_erzeugen", "zustaende_pruefen"):   # SC1
            return _schaden(name, a)
        if name in ("paket_bauen", "pakete_exportieren", "paket_pruefen"):   # PK1
            return _pakete(name, a)
        if name == "grundriss_pruefen":   # GR1
            return _grundriss(a)
        if name in _ton_mcp.NAMEN:   # AU1
            return _ton_mcp.aufruf(name, a)
        if name in _rezepte_mcp.NAMEN:   # WB1
            return _rezepte_mcp.aufruf(name, a)
        return _fehler(f"Unbekanntes Werkzeug: {name}")
    except KeyError as e:
        return _fehler(f"Pflichtangabe fehlt: {e.args[0]}")
    except (FileNotFoundError, ValueError, PermissionError) as e:
        return _fehler(str(e))
    except Exception as e:  # noqa: BLE001
        print(traceback.format_exc(), file=sys.stderr, flush=True)
        return _fehler(f"{type(e).__name__}: {e}")


_KI: dict = {}               # Anmeldung dieser Sitzung (ki_anmelden): name, art


def _nicht_geparkt(projekt: str, auftrag_id: str) -> None:
    """PK1: An geparkten Aufträgen arbeitet niemand – Werkzeuge, die Arbeit beginnen, lehnen ab."""
    from core.dienste import auftraege
    if auftraege.ist_geparkt(auftraege.lade(projekt, auftrag_id)):
        raise ValueError(f"Auftrag {auftrag_id} ist {auftraege.GEPARKT_HINWEIS}.")


def _geparkt_trennen(projekt: str | None, msgs: list[dict]) -> tuple[list[dict], list[dict]]:
    """PK1: (Nachrichten zu nicht geparkten Modellen, Nachrichten zu geparkten – mit geparkt-Hinweis)."""
    from core.dienste import auftraege
    if not projekt:
        return msgs, []
    try:
        gp = auftraege.geparkte_modelle(projekt)
    except OSError:
        return msgs, []
    if not gp:
        return msgs, []
    rein, weg = [], []
    for m in msgs:
        b = m.get("bezug") or {}
        if b.get("modell") and auftraege.modell_geparkt(projekt, b.get("bereich") or None, b["modell"], gp):
            weg.append(dict(m, geparkt=auftraege.GEPARKT_HINWEIS))
        else:
            rein.append(m)
    return rein, weg


def _geparkte_auftraege(liste) -> list[dict]:
    """PK1: geparkte Aufträge ({projekt, auftrag, titel, bereich, modell, status, seit, grund})."""
    from core.dienste import auftraege
    out = []
    for p in liste:
        if not p:
            continue
        try:
            alle = auftraege.geparkte(p)
        except Exception:  # noqa: BLE001
            continue
        for a in alle:
            g = a.get("geparkt") or {}
            out.append({"projekt": p, "auftrag": a.get("id"), "titel": a.get("titel"), "bereich": a.get("bereich"),
                        "modell": a.get("modell"), "status": a.get("status"), "seit": g.get("zeit"),
                        "grund": g.get("grund") or "", "bearbeiten": auftraege.GEPARKT_HINWEIS})
    return out


def _ki_name() -> str:
    from core.dienste import chat
    return _KI.get("name") or (chat.QUELLE.get("name") if chat.QUELLE.get("von") == "ki" else "") or "KI"


def _bilder_anhaengen(teile: list, msgs: list[dict], hoechstens: int = 6) -> None:
    import base64
    n = 0
    for m in reversed(msgs):
        for p in m.get("bilder_pfade") or []:
            if n >= hoechstens:
                return
            try:
                from core.dienste import vorbereitung
                daten = vorbereitung.bild_klein(p)
            except Exception:  # noqa: BLE001
                try:
                    daten = Path(p).read_bytes()
                except OSError:
                    continue
            if p in (m.get("vorbilder_pfade") or []):     # BW1: Vorbild-Bild deutlich vom Bildschirmfoto unterscheiden
                teile.append({"type": "text", "text": f"VORBILD von Timo zu Nachricht {m.get('id')} ({Path(p).name}) – "
                                                      "Gestaltungsvorgabe, nur Referenz, nie als Textur übernehmen:"})
            else:
                teile.append({"type": "text", "text": f"Bild zu Nachricht {m.get('id')} ({Path(p).name}):"})
            teile.append({"type": "image", "mimeType": "image/png", "data": base64.b64encode(daten).decode()})
            n += 1


def _chat(name: str, a: dict) -> dict:
    from core.dienste import chat, ki_verbindung
    projekt = a.get("projekt") or None
    if name == "ki_anmelden":
        s = ki_verbindung.melden(name=a["name"], art=a.get("art"), modellbau=True)
        _KI.update(name=s["name"], art=s["art"])
        if _ALS_SERVER:
            chat.QUELLE.update({"von": "ki", "name": s["name"]})
        offen = {p or "": len(_geparkt_trennen(p, chat.offen(p)["an_ki"])[0]) for p in chat.chats()}
        return _text({"angemeldet": s, "offen_an_ki": {k: v for k, v in offen.items() if v},
                      "hinweis": "Weiter mit chat_offen; danach chat_warten in einer Schleife."})
    if name == "chat_lesen":
        filt = {k: a[k] for k in ("modell", "bereich", "auftrag", "von") if a.get(k)}
        msgs = [chat.mit_pfaden(projekt, m) for m in chat.lesen(projekt, a.get("seit"), filt, int(a.get("grenze") or 50))]
        chat.ki_abgeholt_setzen(projekt, msgs)            # Timo sieht „von KI abgeholt“ (UI13)
        teile = [{"type": "text", "text": json.dumps({"projekt": projekt, "letzte_nr": chat.letzte_nr(projekt),
                                                      "nachrichten": msgs}, ensure_ascii=False, indent=2)}]
        if a.get("bilder"):
            _bilder_anhaengen(teile, msgs)
        return {"content": teile}
    if name == "chat_schreiben":
        von = a.get("von") or "ki"
        if von not in ("ki", "spiel"):                  # CH1: „planer“ (und timo/system) nur aus lokalem Python-Code
            raise ValueError("von: ki oder spiel")
        m = chat.schreiben(projekt, von, a.get("text", ""), name=_ki_name() if von == "ki" else "Spiel",
                           bilder=[str(Path(b).expanduser()) for b in a.get("bilder") or []], bezug=a.get("bezug"),
                           antwort_auf=a.get("antwort_auf"), frage=bool(a.get("frage")), braucht_antwort=False)
        return _text(m)
    if name == "runde_lesen":
        from core.dienste import runden
        r = runden.lesen(a["projekt"], a.get("runde"))
        teile = [{"type": "text", "text": json.dumps(r, ensure_ascii=False, indent=2)}]
        if a.get("bilder", True):
            msgs = [{"id": w["id"], "bilder_pfade": w.get("bilder_pfade"), "vorbilder_pfade": w.get("vorbilder_pfade")}
                    for mo in r.get("modelle") or []
                    for w in mo.get("wuensche") or [] if w.get("bilder_pfade")]
            _bilder_anhaengen(teile, list(reversed(msgs)), 8)
        return {"content": teile}
    if name == "chat_offen":
        liste = [projekt] if projekt else chat.chats()
        _runden_pruefen(projekt)
        out, alle_msgs = {}, []
        weg_msgs = []
        for p in liste:
            o = chat.offen(p)
            o["an_ki"], weg = _geparkt_trennen(p, o["an_ki"])          # PK1: Wünsche zu geparkten Modellen abseits
            weg_msgs += [dict(m, projekt=p) for m in weg]
            if o["an_ki"] or o["fragen_an_timo"]:
                out[p or ""] = {k: [chat.mit_pfaden(p, m) for m in v] for k, v in o.items()}
                alle_msgs += out[p or ""]["an_ki"]
                chat.ki_abgeholt_setzen(p, o["an_ki"])
        if any(m.get("gespraech_art") == "frage" for m in alle_msgs):       # CH1: ❓ Frage/Diskussion – nur antworten
            out = dict(out, frage_hinweis=chat.FRAGE_HINWEIS)
        rl = _runden_laufend(liste)
        if rl:
            out = dict(out, runde_laeuft=True, runden=rl, runden_hinweis=_RUNDE_HINWEIS)
        pl = _plaene_offen(liste)
        if pl:
            out = dict(out, plaene=pl, plaene_hinweis=_PLAN_HINWEIS)
        vb = _vorab_offen(liste)
        if vb:
            out = dict(out, vorab=vb, vorab_hinweis=_VORAB_HINWEIS)
        gp = _geparkte_auftraege(liste)
        if gp or weg_msgs:
            out = dict(out, geparkt=gp, geparkt_hinweis=_GEPARKT_HINWEIS)
            if weg_msgs:
                out["geparkt_nachrichten"] = [{k: m.get(k) for k in ("id", "projekt", "zeit", "text", "bezug", "geparkt")}
                                              for m in weg_msgs]
        teile = [{"type": "text", "text": json.dumps(out or {"hinweis": "Nichts offen."}, ensure_ascii=False, indent=2)}]
        if a.get("bilder", True):
            _bilder_anhaengen(teile, alle_msgs)
        return {"content": teile}
    if name == "chat_warten":
        timeout = max(0.0, min(float(a.get("timeout") or 50), 900.0))
        seit = a.get("seit")
        if isinstance(seit, dict):
            seit = {str(k): int(v) for k, v in seit.items()}
        puls = (lambda: ki_verbindung.melden(wartet=True)) if _ALS_SERVER else None
        if puls:
            puls()
        def nebenbei():                      # etwa alle 20 s: Herzschlag und abgelaufene Bewertungsrunden abschließen
            if puls:
                puls()
            _runden_pruefen(projekt)
        try:
            erg = chat.warten([projekt] if projekt else None, timeout, seit, herzschlag=nebenbei)   # CH1: ohne Planer-Gespräche
        finally:
            if _ALS_SERVER:
                ki_verbindung.melden(wartet=False)
        je = {}
        for m in erg.get("neu") or []:
            je.setdefault(m.get("projekt") or None, []).append(m)
        for p, ms in je.items():
            chat.ki_abgeholt_setzen(p, ms)
        if any(m.get("gespraech_art") == "frage" for m in erg.get("neu") or []):
            erg["frage_hinweis"] = chat.FRAGE_HINWEIS
        if erg.get("neu"):                                   # PK1: Nachrichten zu geparkten Modellen markieren
            markiert = []
            for m in erg["neu"]:
                _r, w = _geparkt_trennen(m.get("projekt") or None, [m])
                markiert.append(w[0] if w else m)
            erg["neu"] = markiert
            if any(m.get("geparkt") for m in markiert):
                erg["geparkt_hinweis"] = _GEPARKT_HINWEIS
        rl = _runden_laufend([projekt] if projekt else [p for p in chat.chats() if p])
        erg["runde_laeuft"] = bool(rl)
        if rl:
            erg["runden"] = rl
            erg["runden_hinweis"] = _RUNDE_HINWEIS
        pl = _plaene_offen([projekt] if projekt else [p for p in chat.chats() if p])
        if pl:
            erg["plaene"] = pl
            erg["plaene_hinweis"] = _PLAN_HINWEIS
        return _text(erg)
    return _fehler(f"Unbekanntes Werkzeug: {name}")


_RUNDE_HINWEIS = ("Timo bewertet gerade (Bewertungsrunde läuft). Noch nicht bauen – weiter chat_warten, bis „🏁 Runde n "
                  "abgeschlossen“ kommt (Knopf oder 5 min Pause); dann runde_lesen(projekt).")


_PLAN_HINWEIS = ("Plan zur Runde (RS1): erst bauen, wenn darf_starten=true – nach Timos „✓ passt, los“ oder ohne Rückmeldung "
                 "ab frist (10 min nach dem Plan). Bis dahin weiter chat_warten. Bei Rückfrage im Plan (status rueckfrage) "
                 "auf seine Antwort warten.")


_GEPARKT_HINWEIS = ("Geparkt (PK1): Timo hat diese Aufträge/Modelle zur Seite gelegt. Nicht bearbeiten, nicht in "
                    "Runden-Pläne aufnehmen, nicht freigeben – auch wenn Nachrichten dazu kommen. Erst wieder, wenn Timo "
                    "sie in der App zurückholt (dann fehlt „geparkt“). Parken/Zurückholen kann nur Timo.")


_VORAB_HINWEIS = ("Vorab geliefert (VL1): Das Spiel hat eine vorläufige Fassung, das Modell bleibt in Arbeit. "
                  "wuensche=true: Timos Wünsche stehen in an_ki – nach den Rückgaben (zurück) und vor freigegeben bauen. "
                  "Ohne Wünsche nichts tun. Den Status vorab setzt nur Timo; du meldest wie sonst in_arbeit bzw. abnahme.")


def _vorab_offen(liste) -> list[dict]:
    """VL1: Aufträge im Status „vorab“ ({projekt, auftrag, titel, bereich, modell, version, wuensche})."""
    from core.dienste import auftraege
    out = []
    for p in liste:
        if not p:
            continue
        try:
            alle = auftraege.liste(p, "vorab")
        except Exception:  # noqa: BLE001
            continue
        for a in alle:
            if auftraege.ist_geparkt(a):              # PK1: steht unter „geparkt“
                continue
            out.append({"projekt": p, "auftrag": a.get("id"), "titel": a.get("titel"), "bereich": a.get("bereich"),
                        "modell": a.get("modell"), "version": a.get("vorab_version"),
                        "wuensche": auftraege.vorab_mit_wuenschen(a)})
    out.sort(key=lambda e: (not e["wuensche"], e["projekt"], e["titel"] or ""))
    return out


def _runden_pruefen(projekt: str | None) -> None:
    """RU1: abgelaufene Bewertungsrunden abschließen (schreibt die Abschlussnachricht, die die KI weckt). RS1: dazu
    abgelaufene Plan-Fristen („⏱ Plan zur Runde n: keine Rückmeldung – KI startet“, weckt die KI ebenso)."""
    try:
        from core.dienste import runden
        runden.ablauf_pruefen(projekt or None)
        runden.plan_ablauf_pruefen(projekt or None)
    except Exception:  # noqa: BLE001
        pass


def _plaene_offen(liste) -> dict:
    """RS1: {projekt: plan_status} der jüngsten Pläne, auf die die KI noch wartet oder die gerade freigegeben wurden
    (Frist eben um bzw. eben bestätigt/beantwortet) – ältere, längst erledigte Pläne nicht."""
    import time
    from core.dienste import runden
    out = {}
    jetzt = time.time()
    for p in liste or []:
        if not p:
            continue
        try:
            st = runden.plan_status(p)
        except Exception:  # noqa: BLE001
            continue
        if st.get("plan") is None:
            continue
        frisch = jetzt - runden._sek(st.get("plan_zeit")) <= runden.PLAN_FRIST_S + runden.PLAN_MELDUNG_BIS_S
        if st["status"] in ("wartet", "rueckfrage") or frisch:
            out[p] = {k: st.get(k) for k in ("runde", "plan", "status", "darf_starten", "auto_start", "frist", "rest_s",
                                             "hinweis")}
    return out


def _runden_laufend(liste) -> dict:
    """{projekt: Stand} der laufenden Bewertungsrunden (leer: keine)."""
    from core.dienste import runden
    out = {}
    for p in liste or []:
        if not p:
            continue
        try:
            st = runden.stand(p)
        except Exception:  # noqa: BLE001
            continue
        if st.get("laeuft"):
            out[p] = {k: st.get(k) for k in ("runde", "seit", "letzte", "rest_s", "text", "wuensche", "modelle")}
    return out


def _rundum(name: str, a: dict) -> dict:
    import base64
    from core.dienste import rundum

    def bild(p, kante=1024):
        return {"type": "image", "mimeType": "image/jpeg", "data": base64.b64encode(rundum.vorschau_jpeg(p, kante)).decode()}

    pfad = str(Path(a["pfad"]).expanduser())
    if name == "rundum_ansehen":
        r = rundum.ansehen(pfad, a.get("parameter"), neu=bool(a.get("neu")))
        return {"content": [{"type": "text", "text": json.dumps(r, ensure_ascii=False, indent=2)},
                            bild(r["equirect_vorschau"]), bild(r["kontaktbogen"])]}
    if name == "rundum_ansicht_ausschneiden":
        r = rundum.ansichten_ausschneiden(pfad, a.get("ansichten"), a.get("vorschlag"), a.get("parameter"))
        return {"content": [{"type": "text", "text": json.dumps(r, ensure_ascii=False, indent=2)}]
                + [bild(v["pfad"], 512) for v in r[:8]]}
    if name == "rundum_als_quelle":
        r = rundum.als_quelle(a["projekt"], a["bereich"], a["modell"], pfad, a.get("ansicht"), a.get("vorschlag"),
                              a.get("parameter"), a.get("als_eingabe", True), notiz=a.get("notiz", ""))
        return {"content": [{"type": "text", "text": json.dumps(r, ensure_ascii=False, indent=2)}, bild(r["pfad"], 768)]}
    return _fehler(f"Unbekanntes Werkzeug: {name}")


_ALS_SERVER = False          # nur als eigener Prozess (main): Herzschlag schreiben und als „ki“ in den Chat


def _herzschlag(client: str | None = None) -> None:
    """KI-Verbindung melden (core/dienste/ki_verbindung.py); die App zeigt daraus „verbunden – zuletzt aktiv vor …“."""
    if not _ALS_SERVER:
        return
    try:
        from core.dienste import chat, ki_verbindung
        s = ki_verbindung.melden(client=client) if client is not None else ki_verbindung.melden()
        if not chat.QUELLE.get("name"):
            chat.QUELLE["name"] = s.get("name") or "KI"
    except Exception:  # noqa: BLE001
        pass


def handle(msg: dict):
    """Eine JSON-RPC-Nachricht verarbeiten; None für Benachrichtigungen."""
    mid = msg.get("id")
    methode = msg.get("method")
    if mid is None:
        return None
    if methode == "initialize":
        ver = (msg.get("params") or {}).get("protocolVersion") or PROTOCOL_DEFAULT
        _herzschlag(client=((msg.get("params") or {}).get("clientInfo") or {}).get("name") or "")
        res = {"protocolVersion": ver, "capabilities": {"tools": {}},
               "serverInfo": {"name": "knetomati", "version": VERSION}, "instructions": INSTRUCTIONS}
    elif methode == "ping":
        res = {}
    elif methode == "tools/list":
        res = {"tools": tools()}
    elif methode == "tools/call":
        p = msg.get("params") or {}
        _herzschlag()
        res = call_tool(p.get("name", ""), p.get("arguments") or {})
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Methode unbekannt: {methode}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": res}


def main() -> None:
    global _ALS_SERVER
    _ALS_SERVER = True
    try:
        from core.dienste import chat
        chat.QUELLE.update({"von": "ki", "name": ""})   # Notizen im Auftragsverlauf kommen von der KI
    except Exception:  # noqa: BLE001
        pass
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
    try:
        from core.dienste import ki_verbindung
        ki_verbindung.abmelden()
    except Exception:  # noqa: BLE001
        pass


if __name__ == "__main__":
    main()
