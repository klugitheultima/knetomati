# Knet-O-MatI

Knet-O-MatI ist ein lokales Programm für die Arbeit an 3D-Modellen. Der Name steht für „Kneten“ mit KI: Bilder werden mit lokalen KI-Modellen zu 3D-Modellen geknetet, danach angepasst, geprüft und abgenommen. Das „K“ und das „I“ sind im Logo orange hervorgehoben.

## Status

Prototyp, nicht für Endnutzer. Funktionen und Dateiformate können sich ohne Vorankündigung ändern.

## Voraussetzungen

- Debian, Ubuntu oder Linux Mint
- NVIDIA-Grafikkarte mit mindestens 10 GB VRAM (empfohlen)
- Blender (wird als separates Programm aufgerufen)
- Python-Umgebung mit den Abhängigkeiten des Projekts; die Pfade legt `werkstatt/env.sh` fest

## Installation

Knet-O-MatI wird ohne sudo in einen Werkstatt-Ordner neben dem Programm installiert (`../werkstatt`). Dafür wird [uv](https://docs.astral.sh/uv/) gebraucht, entweder in `../werkstatt/bin/uv` oder im `PATH`.

```bash
./installieren.sh              # Werkstatt, env.sh, Python-Umgebung und alle Pakete
./installieren.sh --desktop    # zusätzlich Eintrag im Startmenü
./installieren.sh --uv-holen   # lädt uv nach ../werkstatt/bin, falls es fehlt
./installieren.sh --trocken    # zeigt nur, was installiert würde
./installieren.sh --help       # alle Optionen
```

Das Skript kann beliebig oft laufen. Vorhandenes bleibt erhalten, Fehlendes wird ergänzt, und eine vorhandene `env.sh` wird nicht überschrieben. Es legt mit uv `../werkstatt/venv-app` an (Python 3.13) und installiert dort:

| Datei | Inhalt | |
|---|---|---|
| `requirements.txt` | PySide6 (mit WebEngine), numpy, Pillow, opencv-python-headless | immer |
| `requirements-optional.txt` | Diktat: faster-whisper, sounddevice (ca. 300 MB, braucht die Systembibliothek PortAudio) | Standard, abwählbar mit `--ohne-diktat` |
| `requirements-dev.txt` | pytest für `./tests.sh` | Standard, abwählbar mit `--ohne-tests` |

Die Auswahl wird gespeichert und gilt auch für spätere Aktualisierungen.

**Automatisch nachinstallieren:** `start.sh` vergleicht bei jedem Start die Prüfsummen der `requirements*.txt` mit dem Merker `../werkstatt/venv-app/.knetomati-pakete`. Kommt nach einem Update eine neue Abhängigkeit dazu, installiert es diese vor dem Start mit uv nach und meldet das im Terminal und als Desktop-Meldung (Protokoll: `../werkstatt/logs/installieren.log`). Schlägt das fehl, startet das Programm trotzdem und zeigt den Fehler an. Abschalten lässt sich das mit `KNETOMATI_KEINE_AUTOINSTALLATION=1`.

Blender und der KI-Motor (ComfyUI mit TRELLIS.2) werden getrennt eingerichtet und sind nicht Teil dieses Skripts.

## Start

```bash
./start.sh
```

Das Skript liest `../werkstatt/env.sh`, falls vorhanden, prüft die Abhängigkeiten (siehe oben) und startet dann `main.py` in der Python-Umgebung der Werkstatt. Ohne `env.sh` muss die Umgebungsvariable `KIW` gesetzt sein.

Tests ohne GPU-Anteil:

```bash
./tests.sh
```

## Lizenz

Knet-O-MatI steht unter der MIT-Lizenz, siehe `LICENSE`. Die Lizenzen der verwendeten Fremdkomponenten stehen in `THIRD_PARTY_LICENSES.md`.
