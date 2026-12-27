"""Gestaltungssystem von Knet-O-MatI („Knetlabor bei Nacht“) – Doku: planung/technik/ds1_gestaltung.md.

Leitfarbe ist geschmolzenes Orange (die Knete), Cyan zeigt „hier kannst du etwas tun / Info“, Magenta steht für die KI.
Alle Farben, Schriftgrößen, Abstände und Ecken hängen an den Tabellen unten – Widgets sollen keine eigenen Werte erfinden.
"""

from __future__ import annotations

# ------------------------------------------------------------------------------------------------ Farben
# Kontraste (WCAG): text/panel 15:1, dim/panel 9,7:1, platzhalter/eingabe 5,1:1, aus/panel 4,2:1 (deaktiviert, bewusst leiser)
FARBEN = {
    "bg": "#0f0a1c", "panel": "#1a1230", "panel2": "#251a42", "line": "#3d2f6b", "text": "#f6f2ff", "dim": "#c4bbe8",
    "accent": "#ff8a2a", "accent2": "#ffb066", "accent_tief": "#e0600f",
    "ok": "#3fe6a4", "warn": "#ffd04a", "bad": "#ff4d6d", "blue": "#00e5ff",
    "cyan": "#00e5ff", "magenta": "#ff2bd6", "violett": "#8b6cff",
    # Eingabefelder: deutlich heller als die Flächen, damit man sieht, wo man schreibt
    "eingabe": "#2a2049", "eingabe_hover": "#30255a", "eingabe_fokus": "#362a63", "feld_rand": "#5d4c9a",
    "platzhalter": "#a49ad0", "aus": "#7d74a8", "auswahl": "#3a2312",
    # weitere Flächen
    "auf_akzent": "#1c0b00", "bild_dunkel": "#0b0716", "buehne": "#110b22",
    "schach_a": "#17102b", "schach_b": "#1e1536", "schalter_an": "#ffffff", "schalter_aus": "#c4bbe8",
    "linie_weich": "#2c2250", "tooltip_bg": "#251a42", "tooltip_text": "#f6f2ff",
}

# ------------------------------------------------------------------------------------------------ Schrift
# Grundschrift Ubuntu Sans (gut lesbar, freundlich), Überschriften „Ubuntu“ schmal und fett (Plakat-Optik, siehe kopf_schrift()).
SCHRIFT = {
    "familie": '"Ubuntu Sans", "Ubuntu", "Noto Sans", "DejaVu Sans", sans-serif',
    "kopf": '"Ubuntu", "Ubuntu Sans", "Noto Sans", sans-serif',
    "mono": '"Ubuntu Sans Mono", "Ubuntu Mono", "DejaVu Sans Mono", monospace',
}
# Größen-Skala in px (Fließtext nie unter 14, kleinste Beschriftung 12)
# „chat“: Fließtext in Chat-Blasen (lange Texte, viel gelesen – UI14: eine Stufe größer als „text“).
# Gesamtgröße der Oberfläche: Einstellung „Schriftgröße / Zoom“ (app/zoom.py, QT_SCALE_FACTOR) – hier nichts hochdrehen.
GROESSE = {"mini": 12, "klein": 13, "basis": 14, "text": 15, "chat": 16, "gross": 17, "h3": 17, "h2": 22, "h1": 30, "held": 40}

# Abstände-Raster (4er-Schritte)
ABSTAND = {"xs": 4, "s": 8, "m": 12, "l": 16, "xl": 24, "xxl": 32}


def _ecken(tl, tr, br, bl) -> str:
    """Asymmetrische Rundungen (QSS kennt nur die Einzelwerte) – die „organische“ Handschrift: zwei Ecken weich, zwei knapp."""
    return (f"border-top-left-radius: {tl}px; border-top-right-radius: {tr}px; "
            f"border-bottom-right-radius: {br}px; border-bottom-left-radius: {bl}px;")


KONST = {
    "schrift": SCHRIFT["familie"], "schrift_mono": SCHRIFT["mono"], "schrift_kopf": SCHRIFT["kopf"],
    "schrift_px": f"{GROESSE['basis']}px", "radius": "14px", "radius_klein": "10px", "radius_pille": "14px",
    **{f"px_{k}": f"{v}px" for k, v in GROESSE.items()},
    "r_knopf": _ecken(14, 5, 14, 5), "r_feld": _ecken(12, 5, 12, 5), "r_karte2": _ecken(18, 6, 18, 6),
    "r_pille": _ecken(14, 5, 14, 5), "r_gross": _ecken(22, 7, 22, 7), "r_ablage": _ecken(30, 9, 30, 9),
    "r_segment_l": _ecken(13, 0, 0, 13), "r_segment_r": _ecken(0, 13, 13, 0),
    "verlauf_orange": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ffab4c, stop:0.55 #ff8a2a, stop:1 #ff5e1a)",
    "verlauf_orange_hell": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ffc47a, stop:1 #ff7d30)",
    "verlauf_orange_tief": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #f07a22, stop:1 #d4500c)",
    "verlauf_balken": "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ff8a2a, stop:0.6 #ff4f9a, stop:1 #ff2bd6)",
    "verlauf_gefahr": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ff6f86, stop:1 #e0284f)",
    "flaeche_glas": "rgba(37, 26, 66, 170)", "flaeche_glas_hover": "rgba(52, 36, 92, 200)",
}

# ------------------------------------------------------------------------------------------------ Status-Sprache
# Jede Status-Art hat eine eigene kräftige Farbe UND ein Symbol (nicht nur Farbe – auch für Farbschwache lesbar).
STATUS = {
    "neu":       {"farbe": "#3db8ff", "symbol": "✦", "text": "neu"},
    "arbeit":    {"farbe": "#ff9a3c", "symbol": "⟳", "text": "in Arbeit"},
    "zurueck":   {"farbe": "#ffd04a", "symbol": "↺", "text": "zurück"},
    "abnahme":   {"farbe": "#ff4fd8", "symbol": "◉", "text": "wartet auf dich"},
    "fertig":    {"farbe": "#3fe6a4", "symbol": "✓", "text": "fertig"},
    "fehler":    {"farbe": "#ff4d6d", "symbol": "⚠", "text": "Fehler"},
    "aus":       {"farbe": "#9a91c4", "symbol": "○", "text": "verworfen"},
    # Auftrag lebt in einem neueren Auftrag desselben Modells weiter (zählt nicht als offen, wartet auf niemanden)
    "zusammen":  {"farbe": "#8fb3d9", "symbol": "⇢", "text": "zusammengeführt"},
    # VL1: vorab geliefert – das Spiel hat eine vorläufige Fassung, die Arbeit am Modell geht weiter
    "vorab":     {"farbe": "#4fd0e6", "symbol": "🔄", "text": "vorab – in Arbeit"},
    # PK1: Timo hat Auftrag/Modell zur Seite gelegt – niemand bearbeitet es, bis er es zurückholt
    "geparkt":   {"farbe": "#b7a6ff", "symbol": "🅿️", "text": "geparkt"},
}
# Ältere Schnittstelle (Projektbaum, Entscheiden): Status -> Farbe
STATUS_FARBEN = {k: v["farbe"] for k, v in STATUS.items()}

_QSS = """
* { font-family: %(schrift)s; font-size: %(schrift_px)s; }
QMainWindow, QDialog, QWidget#wurzel { background: %(bg)s; }
QWidget { background: transparent; color: %(text)s; }
QDialog { background: %(panel)s; border: 1px solid %(line)s; }
QLabel { background: transparent; }
QToolTip { background: %(tooltip_bg)s; color: %(tooltip_text)s; border: 1px solid %(cyan)s; padding: 6px 10px; font-size: %(px_klein)s; }

/* Flächen mit eigener Zeichnung (app/ui/deko.py: Flaeche) bleiben im QSS leer */
QFrame[rolle="panel"], QWidget[rolle="panel"], QFrame[rolle="kopf"], QFrame[rolle="fuss"], QFrame[rolle="seite"],
QWidget[rolle="seite"], QFrame[rolle="seiter"], QFrame[rolle="karte"], QFrame[rolle="spalte"], QFrame[rolle="leiste"],
QFrame[rolle="leiste_u"], QFrame[rolle="kapsel"] { background: transparent; border: 0; }
QFrame[rolle="karte2"] { background: %(flaeche_glas)s; border: 1px solid %(line)s; %(r_karte2)s }
QFrame[rolle="karte2"]:hover { border-color: %(accent)s; background: %(flaeche_glas_hover)s; }
QFrame[rolle="gpu"] { background: rgba(20, 90, 64, 120); border: 1px solid #2fb07e; %(r_pille)s }
QFrame[rolle="gpu_belegt"] { background: rgba(110, 60, 12, 140); border: 1px solid #d07a20; %(r_pille)s }
QFrame[rolle="ablage"] { background: rgba(255, 138, 42, 10); border: 2px dashed #6a58b0; %(r_ablage)s }
QFrame[rolle="ablage"]:hover, QFrame[rolle="ablage"][ziehen="true"] { border-color: %(accent)s; background: rgba(255, 138, 42, 30); }
QFrame[rolle="pille"] { background: rgba(37, 26, 66, 220); border: 1px solid %(line)s; %(r_pille)s }
QFrame[rolle="wunsch"] { background: %(flaeche_glas)s; border: 1px solid %(line)s; %(r_karte2)s }
QFrame[rolle="wunsch"]:hover { border-color: %(magenta)s; }
QFrame[rolle="buehne"], QLabel#ansichtFallback { background: %(buehne)s; color: %(dim)s; }

/* ---- Text-Stufen */
QLabel[rolle="dim"] { color: %(dim)s; }
QLabel[rolle="text"] { color: %(text)s; font-size: %(px_text)s; }
QLabel[rolle="ablagetext"] { color: %(text)s; font-size: 20px; }
QLabel[rolle="klein"] { color: %(dim)s; font-size: %(px_mini)s; }
QLabel[rolle="h1"] { font-family: %(schrift_kopf)s; font-size: %(px_h1)s; font-weight: 800; color: #ffffff; }
QLabel[rolle="h2"] { font-family: %(schrift_kopf)s; font-size: %(px_h2)s; font-weight: 700; color: #ffffff; }
QLabel[rolle="h3"] { font-family: %(schrift_kopf)s; color: %(accent2)s; font-size: %(px_h3)s; font-weight: 700; margin-top: 8px; }
QLabel[rolle="abschnitt"] { font-family: %(schrift_kopf)s; color: %(accent2)s; font-size: %(px_gross)s; font-weight: 700; margin-top: 10px; }
QLabel[rolle="unterzeile"] { color: %(dim)s; font-size: %(px_klein)s; }
QLabel[rolle="unterzeile_aus"] { color: %(aus)s; font-size: %(px_klein)s; }
QLabel[rolle="ok"] { color: %(ok)s; } QLabel[rolle="warn"] { color: %(warn)s; } QLabel[rolle="bad"] { color: %(bad)s; }
QLabel[rolle="nr"] { background: %(verlauf_orange)s; color: %(auf_akzent)s; border-radius: 10px; font-size: %(px_mini)s; font-weight: 800; }
QLabel[rolle="nr"][erledigt="true"] { background: %(ok)s; }
QLabel[rolle="md"] { background: %(eingabe)s; border: 1px solid %(line)s; %(r_karte2)s padding: 12px;
    font-family: %(schrift_mono)s; font-size: %(px_klein)s; color: #e4defc; }
QLabel[rolle="zitat"] { background: rgba(42, 32, 73, 200); border: 1px solid %(line)s; border-left: 4px solid %(accent)s; %(r_karte2)s padding: 12px 16px; color: #ffffff; font-size: %(px_text)s; }
QTextBrowser { background: rgba(37, 26, 66, 200); border: 1px solid %(line)s; %(r_karte2)s padding: 14px; color: %(text)s; font-size: %(px_text)s;
    selection-background-color: %(accent)s; selection-color: %(auf_akzent)s; }
QLabel[rolle="etikett"] { font-size: %(px_mini)s; padding: 1px 8px; border-radius: 9px; background: %(line)s; font-weight: 600; }
QLabel[rolle="etikett"][art="ki"] { border: 1px solid %(magenta)s; color: #ff9cee; background: rgba(255,43,214,30); }
QLabel[rolle="etikett"][art="skript"] { border: 1px solid %(cyan)s; color: #8ff6ff; background: rgba(0,229,255,24); }
QLabel[rolle="plakette"] { background: %(verlauf_orange)s; color: %(auf_akzent)s; border-radius: 9px; font-size: %(px_mini)s; font-weight: 800; padding: 0 6px; }

/* ---- Knöpfe: Stufen  Haupt (primaer) · Neben (Standard) · Gefahr · Werkzeug · Leise (flach) */
QPushButton { background: rgba(48, 36, 88, 220); border: 1px solid #54448f; %(r_knopf)s padding: 7px 14px; color: %(text)s; font-weight: 600; }
QPushButton:hover { border-color: %(cyan)s; background: rgba(0, 229, 255, 34); color: #ffffff; }
QPushButton:pressed { background: rgba(0, 229, 255, 60); }
QPushButton:focus { border-color: %(accent2)s; }
QPushButton:disabled { color: %(aus)s; border: 1px dashed %(linie_weich)s; background: rgba(26,18,48,120); font-weight: 400; }
QPushButton:checked { background: rgba(255, 138, 42, 52); border-color: %(accent)s; color: %(accent2)s; }
QPushButton:disabled:hover { border-color: %(linie_weich)s; background: rgba(26,18,48,120); }
QPushButton[rolle="primaer"] { background: %(verlauf_orange)s; border: 1px solid #ffc283; color: %(auf_akzent)s; font-weight: 800; padding: 8px 18px; }
QPushButton[rolle="primaer"]:hover { background: %(verlauf_orange_hell)s; border-color: #ffe0bd; color: %(auf_akzent)s; }
QPushButton[rolle="primaer"]:pressed { background: %(verlauf_orange_tief)s; }
QPushButton[rolle="primaer"]:focus { border: 2px solid #ffffff; }
QPushButton[rolle="primaer"]:disabled { background: rgba(58, 48, 100, 120); border: 1px dashed #54448f; color: %(aus)s; font-weight: 600; }
QPushButton[rolle="gross"] { padding: 12px 22px; font-size: %(px_gross)s; %(r_gross)s }
QPushButton[rolle="leise"] { background: transparent; border: 1px solid transparent; color: %(dim)s; }
QPushButton[rolle="leise"]:hover { color: #ffffff; border-color: %(line)s; background: rgba(255,255,255,12); }
QPushButton[rolle="segment"] { border: 0; border-right: 1px solid %(line)s; padding: 7px 10px; background: transparent; border-radius: 0px; }
QPushButton[rolle="segment"][lage="erste"] { %(r_segment_l)s }
QPushButton[rolle="segment"][lage="letzte"] { %(r_segment_r)s border-right: 0; }
QPushButton[rolle="segment"]:hover { background: rgba(0, 229, 255, 30); }
QPushButton[rolle="segment"][lage="erste"]:checked, QPushButton[rolle="segment"][lage="erste"]:hover { %(r_segment_l)s }
QPushButton[rolle="segment"][lage="letzte"]:checked, QPushButton[rolle="segment"][lage="letzte"]:hover { %(r_segment_r)s }
QPushButton[rolle="segment"]:checked { background: %(verlauf_orange)s; color: %(auf_akzent)s; font-weight: 800; }
QPushButton[rolle="option"] { text-align: left; padding: 8px 14px; border-radius: 0px; %(r_feld)s }
QPushButton[rolle="option"]:checked { background: rgba(255, 138, 42, 52); border: 1px solid %(accent)s; color: %(accent2)s; font-weight: 800; }
QPushButton[rolle="option"]:disabled { color: %(aus)s; border: 1px dashed #3a3470; background: rgba(23,18,51,60); }
QPushButton[rolle="falter"] { background: transparent; border: 0; border-bottom: 1px solid %(linie_weich)s; border-radius: 0px; text-align: left; padding: 7px 2px; color: %(accent2)s; font-weight: 700; }
QPushButton[rolle="falter"]:hover { background: rgba(255, 138, 42, 18); border-bottom-color: %(accent)s; }
QPushButton[rolle="falter"]:checked { background: transparent; color: %(accent2)s; border-color: %(linie_weich)s; }
QPushButton[rolle="werkzeug_gross"] { padding: 0px; font-size: %(px_mini)s; %(r_pille)s }
QPushButton::menu-indicator { image: none; width: 0px; }
QPushButton[rolle="farbe"] { padding: 4px 10px; }
QPushButton[rolle="mikro"] { border-radius: 16px; padding: 0; font-size: 16px; background: rgba(255,43,214,26); border-color: rgba(255,43,214,120); }
QPushButton[rolle="mikro"]:hover { background: rgba(255,43,214,60); border-color: #ff2bd6; }
QPushButton[rolle="mikro"]:checked { background: %(bad)s; border-color: %(bad)s; color: #fff; }
QPushButton[rolle="mikro"]:disabled { color: #55527a; }
QPushButton[rolle="werkzeug"] { padding: 5px 8px; font-size: %(px_klein)s; font-weight: 500; %(r_pille)s }
QPushButton[rolle="durchsichtig"] { background: rgba(15,10,28,190); }
QPushButton[rolle="durchsichtig"]:checked { border-color: %(accent)s; color: %(accent2)s; background: rgba(40,20,10,210); }
QPushButton[rolle="gefahr"] { border-color: rgba(255,77,109,140); color: #ffb3c1; }
QPushButton[rolle="gefahr"]:hover { border-color: %(bad)s; background: rgba(255,77,109,40); color: #ffffff; }
QPushButton[gross="true"] { padding: 12px 22px; font-size: %(px_gross)s; %(r_gross)s }

QToolButton[rolle="nav"] { background: transparent; border: 0; color: %(dim)s; font-size: %(px_mini)s; padding: 8px 2px; }

/* ---- Eingabefelder: hell, großer Text, klarer Fokus (oranger Rand + hellere Fläche) */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: %(eingabe)s; border: 1px solid %(feld_rand)s; %(r_feld)s padding: 7px 12px; font-size: %(px_text)s;
    color: #ffffff; selection-background-color: %(accent)s; selection-color: %(auf_akzent)s; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { min-height: 22px; }
QLineEdit:hover, QPlainTextEdit:hover, QTextEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover { border-color: #8170c8; background: %(eingabe_hover)s; }
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 2px solid %(accent)s; background: %(eingabe_fokus)s; padding: 6px 11px; }
QLineEdit:disabled, QPlainTextEdit:disabled, QTextEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    background: rgba(26,18,48,160); color: %(aus)s; border: 1px dashed %(linie_weich)s; }
QLineEdit[rolle="suche"] { %(r_pille)s padding-left: 14px; }
QComboBox::drop-down { border: 0; width: 26px; }
QComboBox::down-arrow { image: url(%(bilder)s/pfeil_unten.svg); width: 12px; height: 8px; margin-right: 10px; }
QComboBox QAbstractItemView { background: %(panel2)s; color: %(text)s; border: 1px solid %(accent)s; border-radius: 8px; font-size: %(px_text)s;
    selection-background-color: %(accent)s; selection-color: %(auf_akzent)s; outline: 0; padding: 4px; }
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 20px; border: 0; background: transparent; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url(%(bilder)s/pfeil_oben.svg); width: 10px; height: 7px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url(%(bilder)s/pfeil_unten_klein.svg); width: 10px; height: 7px; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover { background: rgba(255,138,42,40); border-radius: 4px; }
QCheckBox { spacing: 9px; font-size: %(px_basis)s; }
QCheckBox::indicator { width: 18px; height: 18px; border: 1px solid %(feld_rand)s; border-radius: 6px; background: %(eingabe)s; }
QCheckBox::indicator:hover { border-color: %(cyan)s; }
QCheckBox::indicator:checked { background: %(verlauf_orange)s; border-color: %(accent2)s; image: url(%(bilder)s/haken.svg); }
QCheckBox:disabled { color: %(aus)s; }

/* ---- Listen & Bäume */
QTreeWidget, QListWidget, QTableWidget { background: transparent; border: 0; outline: 0; show-decoration-selected: 1; font-size: %(px_basis)s; }
QTreeWidget::item { padding: 5px 3px; border-radius: 8px; }
QTreeWidget::item:hover { background: rgba(0, 229, 255, 26); }
QTreeWidget::item:selected { background: rgba(255, 138, 42, 60); color: #ffffff; border: 1px solid %(accent)s; }
QListWidget::item { border-radius: 12px; }
QListWidget::item:hover { background: rgba(0, 229, 255, 22); }
QListWidget::item:disabled, QListWidget::item:disabled:hover { background: transparent; color: %(aus)s; border: 0; }
QListWidget::item:selected { background: rgba(255, 138, 42, 56); border: 2px solid %(accent)s; }
QTableWidget { gridline-color: %(linie_weich)s; }
QTableWidget::item { padding: 5px; border-bottom: 1px solid %(linie_weich)s; }
QHeaderView::section { background: transparent; color: %(accent2)s; border: 0; border-bottom: 1px solid %(linie_weich)s; padding: 5px 6px; text-align: left; font-weight: 700; }
QPlainTextEdit[rolle="baum"] { font-family: %(schrift_mono)s; font-size: %(px_klein)s; background: %(eingabe)s; %(r_karte2)s padding: 10px 14px; }

QProgressBar { background: rgba(255,255,255,22); border: 0; border-radius: 4px; max-height: 8px; min-height: 8px; text-align: center; color: transparent; }
QProgressBar::chunk { background: %(verlauf_balken)s; border-radius: 4px; }

QScrollBar:vertical { background: transparent; width: 11px; margin: 2px; }
QScrollBar::handle:vertical { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #45387f, stop:1 #6a46a8); border-radius: 4px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: %(accent)s; }
QScrollBar:horizontal { background: transparent; height: 11px; margin: 2px; }
QScrollBar::handle:horizontal { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #45387f, stop:1 #6a46a8); border-radius: 4px; min-width: 28px; }
QScrollBar::handle:horizontal:hover { background: %(accent)s; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollArea { border: 0; }
QSlider::groove:horizontal { height: 6px; background: rgba(255,255,255,30); border-radius: 3px; }
QSlider::sub-page:horizontal { background: %(verlauf_balken)s; border-radius: 3px; }
QSlider::handle:horizontal { background: #ffffff; border: 3px solid %(accent)s; width: 12px; height: 12px; margin: -6px 0; border-radius: 9px; }
QSlider::handle:horizontal:hover { border-color: %(cyan)s; }
QSplitter::handle { background: %(line)s; }
QLabel[rolle="fett"] { font-weight: 700; }
QLabel[rolle="titel_gross"] { font-family: %(schrift_kopf)s; font-size: 36px; font-weight: 800; color: #ffffff; }
QLabel[rolle="symbol_gross"] { font-size: 44px; border: 0; }
QLabel[rolle="symbol_mittel"] { font-size: 22px; border: 0; }
QFrame[rolle="ki_hinweis"] { background: rgba(0, 229, 255, 26); border: 1px solid %(cyan)s; %(r_karte2)s }
QFrame[rolle="vorschau_leiste"] { background: rgba(255, 138, 42, 30); border: 1px solid %(accent)s; %(r_karte2)s }
QFrame[rolle="bereit_leiste"] { background: rgba(63, 230, 164, 24); border: 1px solid %(ok)s; %(r_karte2)s }
QFrame[rolle="bildleiste"] { background: rgba(37,26,66,150); border: 1px solid %(line)s; %(r_karte2)s }
QFrame[rolle="bildleiste"][ziehen="true"] { border: 2px dashed %(cyan)s; background: rgba(0,229,255,20); }
QWidget#bildleiste_innen { background: transparent; }
QFrame[rolle="daumen"] { background: transparent; border: 2px solid transparent; border-radius: 10px; }
QFrame[rolle="daumen"]:hover { border-color: %(feld_rand)s; background: rgba(255,255,255,8); }
QFrame[rolle="daumen"][art="anhang"] { border: 2px dashed %(line)s; }
QFrame[rolle="daumen"][art="anhang"]:hover { border-color: %(cyan)s; }
QFrame[rolle="daumen"][gewaehlt="true"] { border: 2px solid %(accent)s; background: rgba(255,138,42,40); }
QLabel[rolle="daumenbild"] { background: %(bild_dunkel)s; border-radius: 6px; }
QLabel[rolle="daumenname"] { font-size: %(px_mini)s; color: %(dim)s; }
QLabel[rolle="daumenmarke"] { font-size: 11px; font-weight: 700; color: %(dim)s; padding: 0 4px; border-radius: 7px; background: %(line)s; }
QLabel[rolle="daumenmarke"][haupt="true"] { color: %(auf_akzent)s; background: %(accent2)s; }
QLabel[rolle="daumen_plus"] { font-size: %(px_mini)s; color: %(dim)s; border: 2px dashed %(feld_rand)s; border-radius: 10px; background: transparent; }
QLabel[rolle="daumen_plus"]:hover { border-color: %(cyan)s; color: %(text)s; }
QLabel[rolle="editor_info"] { font-size: %(px_klein)s; color: %(dim)s; }
QLabel#anhang_kachel_bild { background: %(bild_dunkel)s; border: 1px solid %(line)s; border-radius: %(radius_klein)s; color: %(dim)s; font-size: 15px; }
QLabel#anhang_kachel_bild[probe="true"] { font-family: %(schrift_mono)s; font-size: 11px; padding: 8px 10px; color: #b9b0dc; }
QLabel[rolle="durchgestrichen"] { text-decoration: line-through; color: %(dim)s; }
QLabel[rolle="bildflaeche"] { background: %(bild_dunkel)s; border: 1px solid %(line)s; border-radius: %(radius_klein)s; color: %(dim)s; }
QLabel[rolle="kachelbild"] { background: %(bild_dunkel)s; border-radius: %(radius_klein)s; font-size: 30px; }
QLabel[rolle="mono"] { font-family: %(schrift_mono)s; font-size: %(px_klein)s; }
QLabel[rolle="punkt"] { border-radius: 5px; background: %(dim)s; }
QLabel[rolle="punkt"][farbe="ok"] { background: %(ok)s; } QLabel[rolle="punkt"][farbe="warn"] { background: %(warn)s; }
QLabel[rolle="punkt"][farbe="bad"] { background: %(bad)s; } QLabel[rolle="punkt"][farbe="blue"] { background: %(cyan)s; }
QLabel[rolle="statusetikett"] { font-size: %(px_mini)s; font-weight: 700; padding: 1px 8px; border-radius: 9px; background: %(line)s; color: #ffffff; min-height: 18px; }
QFrame[rolle="segmentrahmen"] { background: %(eingabe)s; border: 1px solid %(feld_rand)s; border-radius: 14px; }
QFrame[rolle="leerbox"] { background: rgba(37,26,66,130); border: 1px dashed #5d4c9a; %(r_ablage)s }
QFrame[rolle="leerbox"] QLabel { border: 0; }
QListWidget#versionen { background: transparent; border-top: 1px solid %(line)s; }
QMenu { background: %(panel2)s; border: 1px solid %(accent)s; border-radius: 10px; padding: 5px; font-size: %(px_basis)s; }
QMenu::item { padding: 7px 22px; border-radius: 7px; } QMenu::item:selected { background: %(accent)s; color: %(auf_akzent)s; }
QMenu::item:disabled { color: %(aus)s; }
QMenu::separator { height: 1px; background: %(line)s; margin: 4px 8px; }
QPushButton[rolle="chip"] { border-radius: 14px; min-height: 18px; padding: 5px 12px; font-size: %(px_klein)s; font-weight: 600; text-align: left;
    background: rgba(255,255,255,10); border: 1px dashed %(feld_rand)s; color: %(dim)s; }
QPushButton[rolle="chip"]:hover { border-style: solid; border-color: %(cyan)s; color: %(text)s; background: rgba(0,229,255,22); }
QPushButton[rolle="chip"]:checked { border: 1px solid %(cyan)s; color: #04161c; font-weight: 800;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #7df3ff, stop:1 #00c8e6); }
QPushButton[rolle="chip"]:checked:hover { background: #a6f7ff; }
QPushButton[rolle="chip"][klein="true"] { padding: 3px 9px; border-radius: 10px; min-height: 16px; }
"""


def qss(schrift_faktor: float = 1.0) -> str:
    """Liefert das Stylesheet als Text.

    ``schrift_faktor``: alle Schriftgrößen (``font-size: …px``) mit diesem Faktor – die Sofort-Vorschau der Zoom-Einstellung
    (app/zoom.py). Die eigentliche Vergrößerung von allem (Abstände, Symbole, feste Breiten) macht QT_SCALE_FACTOR beim Start."""
    import re
    from pathlib import Path
    bilder = (Path(__file__).resolve().parent / "ui" / "bilder").as_posix()
    text = _QSS % {**FARBEN, **KONST, "bilder": bilder}
    if abs(schrift_faktor - 1.0) > 0.001:
        text = re.sub(r"font-size:\s*(\d+(?:\.\d+)?)px",
                      lambda m: f"font-size: {max(8, round(float(m.group(1)) * schrift_faktor))}px", text)
    return text


def kopf_schrift(widget, px: int | None = None, gewicht: int = 800, schmal: bool = True):
    """Plakat-Überschrift: „Ubuntu“ schmal (Condensed) und fett. Breite lässt sich nur per QFont setzen, nicht per QSS."""
    from PySide6.QtGui import QFont
    f = QFont(widget.font())
    f.setFamilies(["Ubuntu", "Ubuntu Sans", "Noto Sans"])
    if schmal:
        f.setStretch(QFont.Condensed)
        f.setWordSpacing(2.5)
    f.setWeight(QFont.Weight(gewicht))
    if px:
        f.setPixelSize(px)
    widget.setFont(f)
    return widget


def status_art(status: str) -> str:
    """Ordnet einen Modell-/Auftragsstatus einer Status-Art aus STATUS zu."""
    s = (status or "").lower()
    return {
        "neu": "neu", "eingang": "neu", "freigegeben": "neu", "vorbereitet": "neu", "uebernommen": "neu",
        "in_arbeit": "arbeit", "arbeit": "arbeit", "laeuft": "arbeit", "wartend": "arbeit",
        "zurueck": "zurueck", "abnahme": "abnahme",
        "abgenommen": "fertig", "bereitgestellt": "fertig", "fertig": "fertig",
        "fehler": "fehler", "verworfen": "aus", "abgebrochen": "aus", "zusammengefuehrt": "zusammen",
        "vorab": "vorab", "geparkt": "geparkt",
    }.get(s, "neu")


def status_klasse(status: str) -> tuple[str, str]:
    """Ordnet einen Modellstatus einem Etikett (Text, Farbe) zu."""
    s = (status or "").lower()
    tabelle = {
        "neu": "neu", "eingang": "neu", "freigegeben": "freigegeben", "in_arbeit": "in Arbeit", "arbeit": "in Arbeit",
        "abnahme": "Abnahme", "zurueck": "zurück", "abgenommen": "fertig", "bereitgestellt": "fertig", "fertig": "fertig",
        "uebernommen": "übernommen", "verworfen": "verworfen", "vorbereitet": "vorbereitet",
        "zusammengefuehrt": "zusammengeführt", "vorab": "vorab", "geparkt": "geparkt",
    }
    return tabelle.get(s, s or "–"), STATUS[status_art(s)]["farbe"]


def etikett_stil(farbe: str) -> str:
    """Stylesheet für ein farbiges Status-Etikett: getönte Fläche, kräftiger Rand, heller Text in der Statusfarbe."""
    from PySide6.QtGui import QColor
    c = QColor(farbe)
    hell = c.lighter(135).name()
    return (f"background: rgba({c.red()},{c.green()},{c.blue()},46); border: 1px solid {farbe}; color: {hell}; "
            f"font-size: {GROESSE['mini']}px; font-weight: 700; padding: 1px 8px; border-radius: 9px;")
