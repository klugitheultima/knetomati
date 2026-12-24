#!/usr/bin/env bash
# Installiert oder aktualisiert Knet-O-MatI ohne sudo. Mehrfach ausführbar: Vorhandenes bleibt, Fehlendes kommt dazu.
#
#   1. Werkstatt-Ordner und werkstatt/env.sh anlegen (eine vorhandene env.sh bleibt unverändert)
#   2. Programm-Umgebung werkstatt/venv-app mit uv anlegen (Python 3.13) oder die vorhandene nutzen
#   3. requirements.txt (+ requirements-optional.txt, requirements-dev.txt) mit uv installieren
#   4. Merker werkstatt/venv-app/.knetomati-pakete schreiben (Prüfsummen; start.sh vergleicht sie bei jedem Start)
#   5. Optional: Eintrag im Startmenü (--desktop)
set -euo pipefail

SKRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MERKER_NAME=".knetomati-pakete"

hilfe() {
    cat <<'EOF'
Aufruf: ./installieren.sh [Optionen]

  --werkstatt PFAD   Werkstatt-Ordner (Standard: ../werkstatt neben dem Programm)
  --ohne-diktat      optionale Pakete (Diktat: faster-whisper, sounddevice) nicht installieren
  --mit-diktat       optionale Pakete wieder mit installieren
  --ohne-tests       pytest nicht installieren
  --mit-tests        pytest wieder mit installieren
  --desktop          Eintrag im Startmenü anlegen bzw. aktualisieren
  --uv-holen         uv in werkstatt/bin herunterladen, falls es fehlt (Internet, ohne sudo)
  --trocken          nur zeigen, was installiert würde (uv pip install --dry-run), nichts ändern
  --nur-pakete       nur die Python-Pakete prüfen und installieren (so ruft start.sh das Skript auf)
  -h, --help         diese Hilfe

Ohne --ohne-/--mit-Angaben gilt die Auswahl der letzten Installation, beim ersten Mal: alles.
Umgebungsvariable KNETOMATI_PYTHON: Python-Version oder -Pfad für ein neues venv (Standard 3.13).
EOF
}

WERKSTATT_ARG="" DESKTOP=0 UV_HOLEN=0 TROCKEN=0 NUR_PAKETE=0
OPTIONAL="" TESTS=""                         # leer = wie beim letzten Mal (sonst 1/0)
while [ $# -gt 0 ]; do
    case "$1" in
        --werkstatt) WERKSTATT_ARG="${2:?--werkstatt braucht einen Pfad}"; shift ;;
        --werkstatt=*) WERKSTATT_ARG="${1#*=}" ;;
        --ohne-diktat) OPTIONAL=0 ;;
        --mit-diktat) OPTIONAL=1 ;;
        --ohne-tests) TESTS=0 ;;
        --mit-tests) TESTS=1 ;;
        --desktop) DESKTOP=1 ;;
        --uv-holen) UV_HOLEN=1 ;;
        --trocken|--dry-run) TROCKEN=1 ;;
        --nur-pakete) NUR_PAKETE=1 ;;
        -h|--help) hilfe; exit 0 ;;
        *) echo "Unbekannte Option: $1" >&2; hilfe >&2; exit 2 ;;
    esac
    shift
done

info() { echo "Knet-O-MatI: $*"; }
fehler() { echo "Knet-O-MatI: FEHLER: $*" >&2; exit 1; }

# ---------------------------------------------------------------------------------------------- Werkstatt
if [ -n "$WERKSTATT_ARG" ]; then
    mkdir -p "$WERKSTATT_ARG"
    KIW="$(cd "$WERKSTATT_ARG" && pwd)"
elif [ -f "$SKRIPT_DIR/../werkstatt/env.sh" ]; then
    KIW="$(cd "$SKRIPT_DIR/../werkstatt" && pwd)"
elif [ -n "${KIW:-}" ]; then
    mkdir -p "$KIW"
    KIW="$(cd "$KIW" && pwd)"
else
    mkdir -p "$SKRIPT_DIR/../werkstatt"
    KIW="$(cd "$SKRIPT_DIR/../werkstatt" && pwd)"
fi

ENV_DATEI="$KIW/env.sh"
if [ ! -f "$ENV_DATEI" ]; then
    if [ "$TROCKEN" = 1 ]; then
        info "würde $ENV_DATEI anlegen"
    else
        info "lege $ENV_DATEI an"
        {
            echo "# Umgebung der KI-Werkstatt: alles bleibt in diesem Ordner (angelegt von installieren.sh)"
            printf 'export KIW=%q\n' "$KIW"
            echo 'export PATH="$KIW"/bin:$PATH'
            echo 'export UV_CACHE_DIR="$KIW"/cache/uv'
            echo 'export UV_PYTHON_INSTALL_DIR="$KIW"/python'
            echo 'export UV_PYTHON_BIN_DIR="$KIW"/bin'
            echo 'export UV_TOOL_DIR="$KIW"/tools'
            echo 'export HF_HOME="$KIW"/cache/hf'
        } > "$ENV_DATEI"
    fi
fi
KIW_FEST="$KIW"
if [ -f "$ENV_DATEI" ]; then
    # shellcheck disable=SC1090
    source "$ENV_DATEI"
fi
export KIW="$KIW_FEST"                       # die Werkstatt dieses Aufrufs gilt, auch wenn env.sh anderes sagt
export UV_CACHE_DIR="${UV_CACHE_DIR:-$KIW/cache/uv}"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$KIW/python}"
[ "$TROCKEN" = 1 ] || mkdir -p "$KIW/bin" "$KIW/logs" "$KIW/run"

# Nicht zweimal gleichzeitig installieren (z. B. zwei Starts kurz hintereinander)
if [ "$TROCKEN" = 0 ] && command -v flock >/dev/null 2>&1; then
    exec 9>"$KIW/run/installieren.lock"
    if ! flock -w 600 9; then
        fehler "eine andere Installation läuft noch (Sperre $KIW/run/installieren.lock)"
    fi
fi

# ---------------------------------------------------------------------------------------------- uv
UV=""
if [ -x "$KIW/bin/uv" ]; then
    UV="$KIW/bin/uv"
elif command -v uv >/dev/null 2>&1; then
    UV="$(command -v uv)"
elif [ "$UV_HOLEN" = 1 ] && [ "$TROCKEN" = 0 ]; then
    info "lade uv nach $KIW/bin (ohne sudo) …"
    command -v curl >/dev/null 2>&1 || fehler "curl fehlt – uv bitte von Hand nach $KIW/bin legen"
    curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$KIW/bin" UV_NO_MODIFY_PATH=1 sh
    UV="$KIW/bin/uv"
    [ -x "$UV" ] || fehler "uv wurde nicht installiert"
else
    fehler "uv fehlt. Entweder ./installieren.sh --uv-holen oder uv nach $KIW/bin legen (https://docs.astral.sh/uv/)."
fi

# ---------------------------------------------------------------------------------------------- venv
VENV="$KIW/venv-app"
PY="$VENV/bin/python"
MERKER="$VENV/$MERKER_NAME"
if [ ! -x "$PY" ]; then
    if [ -e "$VENV" ] && [ -n "$(ls -A "$VENV" 2>/dev/null)" ]; then
        fehler "$VENV gibt es, aber ohne bin/python (kaputt?). Bitte den Ordner umbenennen oder löschen und neu starten."
    fi
    if [ "$TROCKEN" = 1 ]; then
        info "würde $VENV mit Python ${KNETOMATI_PYTHON:-3.13} anlegen"
    else
        info "lege die Programm-Umgebung $VENV an (Python ${KNETOMATI_PYTHON:-3.13}) …"
        "$UV" venv --python "${KNETOMATI_PYTHON:-3.13}" "$VENV"
    fi
fi

# ---------------------------------------------------------------------------------------------- Auswahl
im_merker() { [ -f "$MERKER" ] && grep -q "  $1\$" "$MERKER"; }
if [ -z "$OPTIONAL" ]; then
    if [ -f "$MERKER" ] && ! im_merker requirements-optional.txt; then OPTIONAL=0; else OPTIONAL=1; fi
fi
if [ -z "$TESTS" ]; then
    if [ -f "$MERKER" ] && ! im_merker requirements-dev.txt; then TESTS=0; else TESTS=1; fi
fi
DATEIEN=(requirements.txt)
[ "$OPTIONAL" = 1 ] && [ -f "$SKRIPT_DIR/requirements-optional.txt" ] && DATEIEN+=(requirements-optional.txt)
[ "$TESTS" = 1 ] && [ -f "$SKRIPT_DIR/requirements-dev.txt" ] && DATEIEN+=(requirements-dev.txt)
ARGS=()
for d in "${DATEIEN[@]}"; do ARGS+=(-r "$SKRIPT_DIR/$d"); done

# ---------------------------------------------------------------------------------------------- Pakete
if [ "$TROCKEN" = 1 ]; then
    if [ -x "$PY" ]; then
        info "Trockenlauf: ${DATEIEN[*]}"
        "$UV" pip install --python "$PY" --dry-run "${ARGS[@]}"
    else
        info "Trockenlauf: würde ${DATEIEN[*]} in das neue venv installieren"
    fi
    exit 0
fi
info "installiere bzw. prüfe ${DATEIEN[*]} …"
"$UV" pip install --python "$PY" "${ARGS[@]}"
(cd "$SKRIPT_DIR" && sha256sum "${DATEIEN[@]}") > "$MERKER.tmp"
mv "$MERKER.tmp" "$MERKER"
info "Pakete sind aktuell."

[ "$NUR_PAKETE" = 1 ] && exit 0

# ---------------------------------------------------------------------------------------------- Startmenü
if [ "$DESKTOP" = 1 ]; then
    ZIEL="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
    mkdir -p "$ZIEL"
    exec_pfad="$SKRIPT_DIR/start.sh"
    exec_pfad="${exec_pfad//\\/\\\\}"; exec_pfad="${exec_pfad//\"/\\\"}"
    exec_pfad="${exec_pfad//\`/\\\`}"; exec_pfad="${exec_pfad//\$/\\\$}"
    cat > "$ZIEL/knetomati.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Knet-O-MatI
GenericName=Bild zu 3D-Modell
Comment=Macht aus Bildern spielfertige 3D-Modelle (lokal)
Exec="$exec_pfad"
Path=$SKRIPT_DIR
Icon=$SKRIPT_DIR/daten/symbol/knetomati_256.png
Terminal=false
Categories=Graphics;3DGraphics;
StartupWMClass=knetomati
StartupNotify=true
EOF
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$ZIEL" >/dev/null 2>&1 || true
    info "Startmenü-Eintrag: $ZIEL/knetomati.desktop"
fi

if [ "$KIW" != "$(cd "$SKRIPT_DIR/.." && pwd)/werkstatt" ]; then
    info "Hinweis: Die Werkstatt liegt nicht neben dem Programm. Start dann mit:  KIW=$(printf '%q' "$KIW") ./start.sh"
fi
info "Fertig. Start: ./start.sh"
