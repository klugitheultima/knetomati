#!/usr/bin/env bash
# Startet Knet-O-MatI. Ohne Argumente wird die Oberfläche gestartet, weitere Argumente gehen an main.py.
#
# Vor dem Start ein schneller Abgleich: Passen die Prüfsummen von requirements*.txt zum Merker in
# werkstatt/venv-app/.knetomati-pakete? Wenn nicht (neue Abhängigkeit, frisches venv), installiert
# installieren.sh --nur-pakete die fehlenden Pakete mit uv nach. Klappt das nicht, startet das Programm
# trotzdem und zeigt die Fehlermeldung. Abschalten: KNETOMATI_KEINE_AUTOINSTALLATION=1.
set -eo pipefail

SKRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_DATEI="$SKRIPT_DIR/../werkstatt/env.sh"

if [ -f "$ENV_DATEI" ]; then
    # shellcheck disable=SC1090
    source "$ENV_DATEI"
fi

if [ -z "${KIW:-}" ]; then
    echo "Fehler: KIW ist nicht gesetzt (werkstatt/env.sh fehlt und keine Umgebungsvariable KIW)." >&2
    echo "Zum Einrichten: $SKRIPT_DIR/installieren.sh" >&2
    exit 1
fi

PY="$KIW/venv-app/bin/python"
MERKER="$KIW/venv-app/.knetomati-pakete"

melden() {   # $1 = Dringlichkeit (normal/critical), $2 = Text; Terminal und, wenn möglich, Desktop-Meldung
    echo "Knet-O-MatI: $2" >&2
    if command -v notify-send >/dev/null 2>&1 && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
        notify-send -u "$1" -i "$SKRIPT_DIR/daten/symbol/knetomati_256.png" "Knet-O-MatI" "$2" >/dev/null 2>&1 || true
    fi
}

pakete_aktuell() {
    [ -x "$PY" ] && [ -f "$MERKER" ] && (cd "$SKRIPT_DIR" && sha256sum --status -c "$MERKER" 2>/dev/null)
}

if [ "${KNETOMATI_KEINE_AUTOINSTALLATION:-0}" = 0 ] && [ -f "$SKRIPT_DIR/requirements.txt" ] && ! pakete_aktuell; then
    melden normal "Abhängigkeiten fehlen oder haben sich geändert – installiere sie mit uv nach (Protokoll: werkstatt/logs/installieren.log) …"
    mkdir -p "$KIW/logs"
    if "$SKRIPT_DIR/installieren.sh" --nur-pakete --werkstatt "$KIW" 2>&1 | tee "$KIW/logs/installieren.log"; then
        echo "Knet-O-MatI: Abhängigkeiten sind aktuell."
    else
        FEHLERTEXT="Nachinstallieren der Abhängigkeiten ist fehlgeschlagen – Knet-O-MatI startet trotzdem, manches fehlt evtl. Details: $KIW/logs/installieren.log"
        melden critical "$FEHLERTEXT"
        export KNETOMATI_ABHAENGIGKEITEN_FEHLER="$FEHLERTEXT"
    fi
fi

if [ ! -x "$PY" ]; then
    melden critical "Die Programm-Umgebung $KIW/venv-app fehlt. Bitte $SKRIPT_DIR/installieren.sh ausführen."
    exit 1
fi

cd "$SKRIPT_DIR"
exec "$PY" main.py "$@"
