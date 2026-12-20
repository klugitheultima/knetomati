#!/usr/bin/env bash
# Startet die Tests ohne GPU-Tests. Weitere Argumente werden an pytest angehängt.
set -eo pipefail

SKRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_DATEI="$SKRIPT_DIR/../werkstatt/env.sh"

if [ -f "$ENV_DATEI" ]; then
    # shellcheck disable=SC1090
    source "$ENV_DATEI"
fi

if [ -z "${KIW:-}" ]; then
    echo "Fehler: KIW ist nicht gesetzt (werkstatt/env.sh fehlt und keine Umgebungsvariable KIW)." >&2
    exit 1
fi

cd "$SKRIPT_DIR"
exec "$KIW/venv-app/bin/python" -m pytest -q tests -m "not gpu" "$@"
