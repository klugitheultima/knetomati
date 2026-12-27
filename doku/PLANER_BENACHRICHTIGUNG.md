# Planer benachrichtigen (schwebender Chat, CH1)

Im schwebenden Chat wählt Timo pro Gespräch, wer antwortet: **🤖 Modellbau-KI** oder **🛠 Planer** (die
Entwicklungs-Session für Programmfragen). Nachrichten an den Planer tragen im Chat das Feld `an: "planer"`. Die
Modellbau-KI sieht sie nie (`chat_offen` und `chat_warten` liefern nur `an = modellbau`).

Damit eine Planer-Session davon erfährt, kann in der **Werkstatt** ein Befehl eingetragen werden, den die App bei jeder
neuen Nachricht von Timo an den Planer im Hintergrund ausführt. Die Einstellung liegt bei den Daten, **nicht im Repo**.
Ohne Einstellung passiert nichts außer dem Chat-Eintrag. Der schwebende Chat zeigt dann „⚠ Planer wird nicht automatisch
benachrichtigt“.

## Einstellung

Datei: `<werkstatt>/daten/planer_benachrichtigung.json`

```json
{
  "befehl": ["/pfad/zu/programm", "--argument", "{datei}"],
  "eingabe": "datei",
  "timeout_s": 60,
  "arbeitsordner": "/pfad/zum/arbeitsordner"
}
```

| Feld | Bedeutung |
|---|---|
| `befehl` | **Liste von Argumenten**, kein Shell-String. Das erste Element ist das Programm. Es läuft ohne Shell (`shell=False`). |
| `eingabe` | `"datei"` (Standard): Die Nachricht steht nur in der Datei `{datei}`. `"stdin"`: dieselbe JSON zusätzlich auf stdin. |
| `timeout_s` | Höchstdauer in Sekunden (Standard 60, höchstens 3600). Danach wird der Befehl abgebrochen. |
| `arbeitsordner` | Optional: Arbeitsordner des Befehls. |

**Platzhalter** in den Argumenten (einfaches Ersetzen, kein Shell-Format):

| Platzhalter | Wert |
|---|---|
| `{datei}` | Pfad der JSON-Datei mit der Nachricht (`<werkstatt>/daten/planer_post/<id>.json`) |
| `{id}` | Nachrichten-ID |
| `{projekt}` | Projekt-ID (leer = allgemeiner Chat) |
| `{gespraech}` | Gesprächs-ID |

Der **Nachrichtentext** kommt nie in die Argumente, nur in die Datei bzw. auf stdin. Dazu setzt die App die
Umgebungsvariablen `KNETOMATI_PLANER_DATEI`, `KNETOMATI_PLANER_ID`, `KNETOMATI_PLANER_PROJEKT` und
`KNETOMATI_PLANER_GESPRAECH`.

Endet der Befehl mit Rückgabe 0, steht unter Timos Nachricht „✓✓ an Planer gemeldet“. Fehler stehen im Protokoll der App
(stderr) und stören den Chat nicht.

## Inhalt der Datei `{datei}`

```json
{
  "id": "20261227120000-a1b2c3",
  "nr": 42,
  "projekt": "demo_projekt",
  "zeit": "2026-12-27T12:00:00+01:00",
  "text": "Warum springt die Ansicht beim Speichern nach oben?",
  "gespraech": "g20261227115900-d4e5f6",
  "gespraech_art": "frage",
  "bezug": {"projekt": "demo_projekt", "modell": "kiste"},
  "anhaenge": [{"art": "seite", "seite": "werkstatt", "titel": "Seite „Werkstatt“"}],
  "bilder_pfade": [],
  "antworten_mit": ["python", "-m", "core.dienste.chat", "planer", "demo_projekt", "<Antworttext>",
                    "--antwort-auf", "20261227120000-a1b2c3"],
  "hinweis": "Antwort im Ordner programm/ mit dem Befehl aus antworten_mit (Text als ein Argument)."
}
```

`gespraech_art`: `"frage"` heißt Frage/Diskussion, also nur antworten und nichts ändern. `"umsetzen"` kommt von Timos
Knopf „🛠 so umsetzen“.

## Antworten (Planer)

Im Ordner `programm/`:

```
python -m core.dienste.chat planer <projekt|-> "<Antworttext>" --antwort-auf <id>
```

- Mit `--antwort-auf` landet die Antwort im Gespräch der beantworteten Nachricht (Feld `gespraech`, `an: planer`). Sie
  gilt für Timo als neu und zählt nicht als offen für die Modellbau-KI. Steht die Nachricht in einem anderen Chat als
  `<projekt>`, nimmt der Befehl den richtigen Chat selbst.
- `--gespraech <id>`: ohne Bezug auf eine bestimmte Nachricht in ein Gespräch schreiben.
- Ohne `--antwort-auf` und `--gespraech` ist es wie bisher ein Hinweis des Planers **an die Modellbau-KI**.
- Offene Fragen an den Planer: `python -m core.dienste.chat planer-offen [<projekt|->]` (JSON-Liste).

## Beispiel: kleines Weckskript

Ein Skript außerhalb des Repos, das den Planer z. B. über ein Terminal- oder Agent-Werkzeug weckt. Der Text wird aus der
Datei gelesen und als **ein** Argument weitergegeben, nie über eine Shell:

```python
#!/usr/bin/env python3
"""planer_wecken.py <datei> – Beispiel. Liest die Nachricht und gibt sie an ein Weck-Werkzeug weiter."""
import json, subprocess, sys

n = json.load(open(sys.argv[1], encoding="utf-8"))
hinweis = (f"Neue Frage an den Planer aus Knet-O-MatI ({n['gespraech_art'] or 'nachricht'}):\n{n['text']}\n\n"
           f"Antwort: {' '.join(n['antworten_mit'][:4])} {n['projekt'] or '-'} \"…\" --antwort-auf {n['id']}")
subprocess.run(["mein-weck-werkzeug", "senden", "--ziel", "planer", "--text", hinweis], check=True)
```

Eintrag dazu:

```json
{"befehl": ["/usr/bin/python3", "/pfad/zu/planer_wecken.py", "{datei}"], "timeout_s": 30}
```

Welche Session geweckt wird, legt der Planer lokal fest (Skript bzw. Werkzeug). Diese Angaben gehören nicht ins Repo.
