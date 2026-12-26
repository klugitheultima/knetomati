"""Schriftgröße / Zoom der ganzen Oberfläche (UI14).

Eine zentrale Größe statt hunderter einzelner px-Werte: Qt vergrößert über ``QT_SCALE_FACTOR`` alles gleichmäßig –
Schriften, Abstände, feste Breiten, Symbole und Bilder. Diese Umgebungsvariable wirkt nur, wenn sie *vor* dem Anlegen der
QApplication gesetzt ist (``vor_qapplication()`` in main.py). Eine Änderung im laufenden Programm wirkt deshalb in zwei
Stufen:

* sofort: die Schriftgrößen des globalen Stylesheets (``live_anwenden``) – eine Vorschau,
* vollständig (Abstände, Symbole, Bilder): nach einem Neustart (Knopf „Jetzt neu starten“, ``neustart_gewuenscht``).

Gespeichert wird in ``<werkstatt>/oberflaeche.json`` (Schlüssel ``zoom``: Prozentzahl oder ``"auto"``). „Automatisch“
richtet sich nach dem Bildschirm (``auto_prozent``); die letzte Messung liegt unter ``zoom_bildschirm``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

STUFEN = (90, 100, 110, 125, 140, 150, 175, 200)
STANDARD = 100
AUTO = "auto"
MIN_LOGISCH = (1184, 860)                   # so viel Platz (logische px) muss nach dem Zoom bleiben
_BASIS_VAR = "KNETOMATI_QT_SCALE_BASIS"      # QT_SCALE_FACTOR, den es schon vor uns gab (wird mitmultipliziert)

_angewandt: int = STANDARD                  # Zoom, mit dem diese Sitzung gestartet ist (QT_SCALE_FACTOR)
neustart_gewuenscht = False                 # main.py startet nach dem Beenden neu, wenn True


# ---------------------------------------------------------------------------------------------- Rechnen (ohne Qt)
def naechste_stufe(prozent: float) -> int:
    return min(STUFEN, key=lambda s: (abs(s - prozent), s))


def auto_prozent(breite: int, hoehe: int = 0, dpi: float = 0.0) -> int:
    """Sinnvoller Standard für einen Bildschirm (logische Pixel, also nach der Skalierung des Desktops).

    Die Oberfläche ist für etwa 1920 px Breite gebaut und mit 100 % dort eher knapp lesbar. Breitere Bildschirme bekommen
    größere Schrift (2560 px → 125 %; 150 % war Timo zu groß, 26.12.), damit der Platz genutzt wird und nichts winzig wirkt. Grenze: nach dem
    Zoom müssen mindestens 1184 × 860 logische Pixel übrig bleiben, sonst passen Knöpfe nicht mehr. Ein sehr dichter
    Bildschirm (Laptop mit hoher Auflösung ohne Desktop-Skalierung) bekommt eine Stufe mehr."""
    if breite >= 3400:
        p = 175
    elif breite >= 2500:
        p = 125
    elif breite >= 2100:
        p = 110
    elif breite >= 1900:
        p = 110
    else:
        p = 100
    if dpi and 135 <= dpi <= 400 and breite >= 1800:
        p = STUFEN[min(STUFEN.index(p) + 1, len(STUFEN) - 1)]
    while p > STANDARD and (breite * 100 / p < MIN_LOGISCH[0] or (hoehe and hoehe * 100 / p < MIN_LOGISCH[1])):
        p = STUFEN[STUFEN.index(p) - 1]
    return p


def schritt_von(prozent: int, richtung: int) -> int:
    """Nächste Stufe nach oben (+1) oder unten (-1); bleibt an den Enden stehen."""
    i = STUFEN.index(naechste_stufe(prozent))
    return STUFEN[max(0, min(len(STUFEN) - 1, i + (1 if richtung > 0 else -1)))]


# ---------------------------------------------------------------------------------------------- Speichern
def _pfad():
    from core import pfade
    return pfade.werkstatt() / "oberflaeche.json"


def _lesen() -> dict:
    try:
        p = _pfad()
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        return {}


def _schreiben(schluessel: str, wert) -> None:
    from app import merker                                     # gleiche Datei wie die übrige Merkliste (gleicher Cache)
    merker.setze(schluessel, wert)


def einstellung():
    """Gespeicherter Wert: Prozentzahl (int) oder ``"auto"``."""
    w = _lesen().get("zoom", AUTO)
    if isinstance(w, (int, float)) and not isinstance(w, bool):
        return naechste_stufe(w)
    return AUTO


def bildschirm() -> dict:
    """Letzte Messung des Bildschirms ({breite, hoehe, dpi}) oder {}."""
    b = _lesen().get("zoom_bildschirm")
    return b if isinstance(b, dict) and b.get("breite") else {}


def auto_wert() -> int:
    b = bildschirm()
    return auto_prozent(int(b.get("breite", 0)), int(b.get("hoehe", 0)), float(b.get("dpi", 0) or 0)) if b else STANDARD


def gewuenscht() -> int:
    """Zoom, den die Einstellung gerade verlangt (bei „Automatisch“ aus der letzten Bildschirmmessung)."""
    e = einstellung()
    return auto_wert() if e == AUTO else e


def angewandt() -> int:
    """Zoom, mit dem diese Sitzung läuft."""
    return _angewandt


def setzen(wert) -> int:
    """Einstellung speichern (Prozent oder ``"auto"``); Rückgabe: der gewünschte Zoom."""
    _schreiben("zoom", AUTO if wert == AUTO else naechste_stufe(float(wert)))
    return gewuenscht()


def schritt(richtung: int) -> int:
    """Strg+Plus / Strg+Minus: eine Stufe größer/kleiner (verlässt „Automatisch“). Strg+0: ``richtung == 0`` → Automatisch."""
    if richtung == 0:
        return setzen(AUTO)
    return setzen(schritt_von(gewuenscht(), richtung))


# ---------------------------------------------------------------------------------------------- Bildschirm messen
_MESS_SKRIPT = (
    "from PySide6.QtGui import QGuiApplication\n"
    "a = QGuiApplication([])\n"
    "s = a.primaryScreen()\n"
    "g = s.availableGeometry()\n"
    "print(s.geometry().width(), g.height(), round(s.physicalDotsPerInch(), 1))\n"
)


def _messen_extern() -> dict:
    """Erster Start ohne Messung: kurz ein eigenes Qt fragen (QT_SCALE_FACTOR muss vor der echten QApplication stehen)."""
    env = {k: v for k, v in os.environ.items() if k not in ("QT_SCALE_FACTOR", _BASIS_VAR)}
    try:
        r = subprocess.run([sys.executable, "-c", _MESS_SKRIPT], env=env, capture_output=True, text=True, timeout=8)
        b, h, d = r.stdout.strip().split()[-3:]
        return {"breite": int(b), "hoehe": int(h), "dpi": float(d)}
    except Exception:                                          # noqa: BLE001 – Messen ist Komfort
        return {}


def _offscreen() -> bool:
    return os.environ.get("QT_QPA_PLATFORM", "").startswith(("offscreen", "minimal"))


def vor_qapplication() -> int:
    """In main.py vor ``QApplication(...)`` aufrufen: setzt QT_SCALE_FACTOR passend zur Einstellung. Rückgabe: Prozent."""
    global _angewandt
    if einstellung() == AUTO and not bildschirm() and not _offscreen():
        m = _messen_extern()
        if m:
            _schreiben("zoom_bildschirm", m)
    p = gewuenscht()
    try:
        basis = float(os.environ.get(_BASIS_VAR) or os.environ.get("QT_SCALE_FACTOR") or 1.0)
    except ValueError:
        basis = 1.0
    os.environ[_BASIS_VAR] = f"{basis:g}"
    os.environ["QT_SCALE_FACTOR"] = f"{basis * p / 100:g}"
    _angewandt = p
    return p


def nach_qapplication(app) -> None:
    """Bildschirm der laufenden Sitzung merken (für „Automatisch“ beim nächsten Start; Monitorwechsel wird so erkannt)."""
    if _offscreen():
        return
    try:
        s = app.primaryScreen()
        f = _angewandt / 100                                    # Qt meldet Geometrie geteilt durch QT_SCALE_FACTOR
        m = {"breite": round(s.geometry().width() * f), "hoehe": round(s.availableGeometry().height() * f),
             "dpi": round(s.physicalDotsPerInch(), 1)}
        if m != bildschirm():
            _schreiben("zoom_bildschirm", m)
    except Exception:                                          # noqa: BLE001
        pass


# ---------------------------------------------------------------------------------------------- Sofort-Vorschau
def schrift_faktor() -> float:
    """Faktor für die Schriften im Stylesheet, bis der Neustart den Rest nachholt (1.0 = nichts zu tun)."""
    return gewuenscht() / _angewandt if _angewandt else 1.0


def live_anwenden(app=None) -> float:
    """Globales Stylesheet mit angepassten Schriftgrößen neu setzen. Rückgabe: der verwendete Faktor."""
    from PySide6.QtWidgets import QApplication
    from app import theme
    app = app or QApplication.instance()
    f = schrift_faktor()
    if app is not None:
        app.setStyleSheet(theme.qss(f))
    return f


def text_status() -> str:
    """Kurzer Satz für Einstellungen und Meldungen."""
    g, a = gewuenscht(), angewandt()
    if g == a:
        return f"Aktiv: {a} %."
    return (f"Neu: {g} % (gerade aktiv: {a} %). Die Schrift ist schon angepasst – Abstände, Symbole und Bilder "
            "folgen nach einem Neustart.")
