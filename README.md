# Knet-O-MatI

Knet-O-MatI ist ein lokales Programm für die Arbeit an 3D-Modellen. Der Name steht für „Kneten“ mit KI: Bilder werden mit lokalen KI-Modellen zu 3D-Modellen geknetet, danach angepasst, geprüft und abgenommen. Das „K“ und das „I“ sind im Logo orange hervorgehoben.

## Status

Prototyp, nicht für Endnutzer. Funktionen und Dateiformate können sich ohne Vorankündigung ändern.

## Voraussetzungen

- Debian, Ubuntu oder Linux Mint
- NVIDIA-Grafikkarte mit mindestens 10 GB VRAM (empfohlen)
- Blender (wird als separates Programm aufgerufen)
- Python-Umgebung mit den Abhängigkeiten des Projekts; die Pfade legt `werkstatt/env.sh` fest

## Start

```bash
./start.sh
```

Das Skript liest `../werkstatt/env.sh`, falls vorhanden, und startet dann `main.py` in der Python-Umgebung der Werkstatt. Ohne `env.sh` muss die Umgebungsvariable `KIW` gesetzt sein.

Tests ohne GPU-Anteil:

```bash
./tests.sh
```

## Lizenz

Knet-O-MatI steht unter der MIT-Lizenz, siehe `LICENSE`. Die Lizenzen der verwendeten Fremdkomponenten stehen in `THIRD_PARTY_LICENSES.md`.
