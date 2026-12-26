"""Die Welt „🔊 Ton kneten“ (AU1): eigene Navigation und eigene Ansichten, getrennt von „🧊 3D kneten“.

Gemeinsam mit der 3D-Welt bleiben Projekt-Auswahl, Chat, Feedback, Einstellungen und Warteschlange (Hauptfenster)."""
from __future__ import annotations

from app.theme import STATUS

# Navigation der Ton-Welt (Schlüssel, Symbol, Text). Chat und Einstellungen hängt das Hauptfenster gemeinsam an.
TON_ANSICHTEN = [("ton_uebersicht", "🔊", "Übersicht"), ("ton_detail", "🎚️", "Anhören &\nRegler"),
                 ("ton_aufnahme", "🎙️", "Aufnahme"), ("ton_stimmen", "🎭", "Stimmen"), ("ton_musik", "🎵", "Musik")]
TON_SEITEN_TEXT = {"ton_uebersicht": "Alle Töne des Projekts: Geräusche, Stimmen, Musik, Ambiente",
                   "ton_detail": "Anhören, Wellenform, Schieberegler, Wünsche, Abnehmen",
                   "ton_aufnahme": "Sprechtexte Zeile für Zeile einsprechen (Mikrofon)",
                   "ton_stimmen": "Zielstimmen: erfinden oder mit Einwilligung aufnehmen, umwandeln, sprechen lassen",
                   "ton_musik": "Musik hochladen und verwalten (mit Lizenz)"}
# Seiten der Ton-Welt mit Chat-Leiste rechts
TON_LEISTE = ("ton_detail",)

ART_SYMBOL = {"sfx": "💥", "stimme": "🗣️", "musik": "🎵", "ambiente": "🌲"}
STATUS_TON = {"text": ("aus", "nur Text"), "neu": ("neu", "neu"), "abnahme": ("abnahme", "wartet auf dich"),
              "zurueck": ("zurueck", "bei der KI"), "abgenommen": ("fertig", "abgenommen"),
              "bereitgestellt": ("fertig", "geliefert"), "verworfen": ("aus", "verworfen")}


def status_farbe_text(status: str) -> tuple[str, str]:
    k, t = STATUS_TON.get(status or "neu", ("neu", status or "neu"))
    return STATUS[k]["farbe"], t


def zeit(s) -> str:
    if s is None:
        return "–"
    s = float(s)
    return f"{s:.1f} s".replace(".", ",") if s < 60 else f"{int(s // 60)}:{int(s % 60):02d} min"


def aufnahme_datum() -> str:
    from datetime import date
    return date.today().isoformat()


def seiten_bauen(fenster, kontext) -> dict:
    from app.ui.ton.aufnahme import TonAufnahme
    from app.ui.ton.detail import TonDetail
    from app.ui.ton.musik import TonMusik
    from app.ui.ton.stimmen import TonStimmen
    from app.ui.ton.uebersicht import TonUebersicht
    return {"ton_uebersicht": TonUebersicht(fenster, kontext), "ton_detail": TonDetail(fenster, kontext),
            "ton_aufnahme": TonAufnahme(fenster, kontext), "ton_stimmen": TonStimmen(fenster, kontext),
            "ton_musik": TonMusik(fenster, kontext)}
