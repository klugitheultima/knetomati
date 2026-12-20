"""Dunkles Theme von Knet-O-MatI (Farben aus planung/entwurf/oberflaeche.html, :root)."""

from __future__ import annotations

FARBEN = {
    "bg": "#07070f", "panel": "#0d0b1e", "panel2": "#171233", "line": "#2d2759", "text": "#e9e6ff", "dim": "#a29dcf",
    "accent": "#ff8a2a", "accent2": "#ffb066",
    "ok": "#3fe6a4", "warn": "#ffd04a", "bad": "#ff5c8a", "blue": "#00f0ff",
    "cyan": "#00f0ff", "magenta": "#ff2bd6", "violett": "#7a5cff",
    "eingabe": "#080716", "auswahl": "#2d1a1a",
    # weitere Flächen (früher verstreut)
    "auf_akzent": "#140a02", "bild_dunkel": "#05050c", "buehne": "#0a0919",
    "schach_a": "#0e0c20", "schach_b": "#141129", "schalter_an": "#ffffff", "schalter_aus": "#b8b3e0",
    "linie_weich": "#221e45", "tooltip_bg": "#171233", "tooltip_text": "#e9e6ff",
}

def _ecken(tl, tr, br, bl) -> str:
    """Asymmetrische Rundungen (QSS kennt nur die Einzelwerte)."""
    return (f"border-top-left-radius: {tl}px; border-top-right-radius: {tr}px; "
            f"border-bottom-right-radius: {br}px; border-bottom-left-radius: {bl}px;")


# Maße und Schriften – alles Aussehen hängt an diesen Konstanten und am QSS unten.
KONST = {
    "schrift": '"Noto Sans", "Segoe UI", "DejaVu Sans", sans-serif', "schrift_mono": '"DejaVu Sans Mono", monospace',
    "schrift_kopf": '"DejaVu Sans", "Noto Sans", sans-serif',
    "schrift_px": "13px", "radius": "14px", "radius_klein": "10px", "radius_pille": "14px",
    "r_knopf": _ecken(13, 4, 13, 4), "r_feld": _ecken(12, 4, 12, 4), "r_karte2": _ecken(16, 5, 16, 5),
    "r_pille": _ecken(14, 5, 14, 5), "r_gross": _ecken(20, 6, 20, 6), "r_ablage": _ecken(28, 8, 28, 8),
    "r_segment_l": _ecken(13, 0, 0, 13), "r_segment_r": _ecken(0, 13, 13, 0),
    "verlauf_orange": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ffa648, stop:1 #ff6a1e)",
    "verlauf_orange_hell": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ffbd72, stop:1 #ff8a3c)",
    "verlauf_balken": "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ff8a2a, stop:0.6 #ff4f9a, stop:1 #ff2bd6)",
    "flaeche_glas": "rgba(23, 18, 51, 150)", "flaeche_glas_hover": "rgba(44, 30, 84, 190)",
}

# Status-Farben für die kleinen Etiketten im Projektbaum
STATUS_FARBEN = {
    "neu": "#16456e", "arbeit": "#7a4a0c", "abnahme": "#7a2a78", "fertig": "#14684a",
}

_QSS = """
* { font-family: %(schrift)s; font-size: %(schrift_px)s; }
QMainWindow, QDialog, QWidget#wurzel { background: %(bg)s; }
QWidget { background: transparent; color: %(text)s; }
QDialog { background: %(panel)s; border: 1px solid %(line)s; }
QLabel { background: transparent; }
QToolTip { background: %(tooltip_bg)s; color: %(tooltip_text)s; border: 1px solid %(cyan)s; padding: 5px 9px; }

/* Flächen mit eigener Zeichnung (app/ui/deko.py: Flaeche) bleiben im QSS leer */
QFrame[rolle="panel"], QWidget[rolle="panel"], QFrame[rolle="kopf"], QFrame[rolle="fuss"], QFrame[rolle="seite"],
QWidget[rolle="seite"], QFrame[rolle="seiter"], QFrame[rolle="karte"], QFrame[rolle="spalte"], QFrame[rolle="leiste"],
QFrame[rolle="leiste_u"], QFrame[rolle="kapsel"] { background: transparent; border: 0; }
QFrame[rolle="karte2"] { background: %(flaeche_glas)s; border: 1px solid %(line)s; %(r_karte2)s }
QFrame[rolle="karte2"]:hover { border-color: %(cyan)s; background: %(flaeche_glas_hover)s; }
QFrame[rolle="gpu"] { background: rgba(20, 70, 52, 110); border: 1px solid #1f7a58; %(r_pille)s }
QFrame[rolle="gpu_belegt"] { background: rgba(92, 52, 12, 130); border: 1px solid #a8641a; %(r_pille)s }
QFrame[rolle="ablage"] { background: rgba(0, 240, 255, 10); border: 2px dashed #3a4a8a; %(r_ablage)s }
QFrame[rolle="ablage"]:hover, QFrame[rolle="ablage"][ziehen="true"] { border-color: %(accent)s; background: rgba(255, 138, 42, 26); }
QFrame[rolle="pille"] { background: rgba(23, 18, 51, 200); border: 1px solid %(line)s; %(r_pille)s }
QFrame[rolle="wunsch"] { background: %(flaeche_glas)s; border: 1px solid %(line)s; %(r_karte2)s }
QFrame[rolle="wunsch"]:hover { border-color: %(magenta)s; }
QFrame[rolle="buehne"], QLabel#ansichtFallback { background: %(buehne)s; color: %(dim)s; }

QLabel[rolle="dim"] { color: %(dim)s; }
QLabel[rolle="ablagetext"] { color: #d8d3ff; font-size: 19px; }
QLabel[rolle="klein"] { color: %(dim)s; font-size: 11px; }
QLabel[rolle="h2"] { font-family: %(schrift_kopf)s; font-size: 15px; font-weight: 700; color: #ffffff; }
QLabel[rolle="h3"] { font-family: %(schrift_kopf)s; color: %(cyan)s; font-size: 11px; font-weight: 700; margin-top: 8px; }
QLabel[rolle="abschnitt"] { font-family: %(schrift_kopf)s; color: %(cyan)s; font-size: 13px; font-weight: 700; margin-top: 10px; }
QLabel[rolle="unterzeile"] { color: %(dim)s; font-size: 12px; }
QLabel[rolle="unterzeile_aus"] { color: #8f89b8; font-size: 12px; }
QLabel[rolle="ok"] { color: %(ok)s; } QLabel[rolle="warn"] { color: %(warn)s; } QLabel[rolle="bad"] { color: %(bad)s; }
QLabel[rolle="nr"] { background: %(verlauf_orange)s; color: %(auf_akzent)s; border-radius: 9px; font-size: 11px; font-weight: 700; }
QLabel[rolle="nr"][erledigt="true"] { background: %(ok)s; }
QLabel[rolle="md"] { background: %(eingabe)s; border: 1px solid %(line)s; %(r_karte2)s padding: 12px;
    font-family: %(schrift_mono)s; font-size: 12px; color: #d4d0f5; }
QLabel[rolle="zitat"] { background: rgba(5, 4, 16, 170); border: 1px solid %(line)s; border-left: 3px solid %(accent)s; %(r_karte2)s padding: 10px 14px; color: #f1eeff; font-size: 14px; }
QTextBrowser { background: rgba(5, 4, 16, 200); border: 1px solid %(line)s; %(r_karte2)s padding: 12px; color: %(text)s; selection-background-color: %(accent)s; selection-color: %(auf_akzent)s; }
QLabel[rolle="etikett"] { font-size: 10px; padding: 0 6px; border-radius: 8px; background: %(line)s; }
QLabel[rolle="etikett"][art="ki"] { border: 1px solid %(accent)s; color: %(accent2)s; background: rgba(255,138,42,28); }
QLabel[rolle="etikett"][art="skript"] { border: 1px solid %(cyan)s; color: #8ff6ff; background: rgba(0,240,255,24); }
QLabel[rolle="plakette"] { background: %(verlauf_orange)s; color: %(auf_akzent)s; border-radius: 8px; font-size: 10px; font-weight: 700; padding: 0 5px; }

QPushButton { background: rgba(31, 25, 70, 200); border: 1px solid %(line)s; %(r_knopf)s padding: 5px 11px; color: %(text)s; }
QPushButton:hover { border-color: %(cyan)s; background: rgba(0, 240, 255, 28); }
QPushButton:pressed { background: rgba(0, 240, 255, 50); }
QPushButton:disabled { color: #8f89b8; border-color: %(linie_weich)s; background: rgba(23,18,51,90); }
QPushButton:checked { background: rgba(255, 138, 42, 46); border-color: %(accent)s; color: %(accent2)s; }
QPushButton[rolle="primaer"] { background: %(verlauf_orange)s; border: 1px solid #ffb066; color: %(auf_akzent)s; font-weight: 700; }
QPushButton[rolle="primaer"]:hover { background: %(verlauf_orange_hell)s; border-color: #ffd2a0; }
QPushButton[rolle="primaer"]:disabled { background: rgba(58, 52, 96, 120); border: 1px dashed #4a4290; color: #8f89b8; font-weight: 400; }
QPushButton[rolle="gross"] { padding: 11px 20px; font-size: 15px; %(r_gross)s }
QPushButton[rolle="segment"] { border: 0; border-right: 1px solid %(line)s; padding: 6px 6px; background: transparent; border-radius: 0px; }
QPushButton[rolle="segment"][lage="erste"] { %(r_segment_l)s }
QPushButton[rolle="segment"][lage="letzte"] { %(r_segment_r)s border-right: 0; }
QPushButton[rolle="segment"]:hover { background: rgba(0, 240, 255, 28); }
QPushButton[rolle="segment"][lage="erste"]:checked, QPushButton[rolle="segment"][lage="erste"]:hover { %(r_segment_l)s }
QPushButton[rolle="segment"][lage="letzte"]:checked, QPushButton[rolle="segment"][lage="letzte"]:hover { %(r_segment_r)s }
QPushButton[rolle="segment"]:checked { background: %(verlauf_orange)s; color: %(auf_akzent)s; font-weight: 700; }
QPushButton[rolle="option"] { text-align: left; padding: 6px 12px; border-radius: 0px; %(r_feld)s }
QPushButton[rolle="option"]:checked { background: rgba(255, 138, 42, 46); border: 1px solid %(accent)s; color: %(accent2)s; font-weight: 700; }
QPushButton[rolle="option"]:disabled { color: #8f89b8; border: 1px dashed #3a3470; background: rgba(23,18,51,60); }
QPushButton[rolle="farbe"] { padding: 3px 8px; }
QPushButton[rolle="mikro"] { border-radius: 15px; padding: 0; font-size: 15px; }
QPushButton[rolle="mikro"]:checked { background: %(bad)s; border-color: %(bad)s; color: #fff; }
QPushButton[rolle="mikro"]:disabled { color: #55527a; }
QPushButton[rolle="werkzeug"] { padding: 4px 6px; font-size: 12px; %(r_pille)s }
QPushButton[rolle="durchsichtig"] { background: rgba(5,4,14,170); }
QPushButton[rolle="durchsichtig"]:checked { border-color: %(accent)s; color: %(accent2)s; background: rgba(5,4,14,190); }
QPushButton[rolle="gefahr"]:hover { border-color: %(bad)s; background: rgba(255,92,138,30); }
QPushButton[gross="true"] { padding: 11px 20px; font-size: 15px; %(r_gross)s }

QToolButton[rolle="nav"] { background: transparent; border: 0; color: %(dim)s; font-size: 11px; padding: 8px 2px; }

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: rgba(5, 4, 16, 200); border: 1px solid %(line)s; %(r_feld)s padding: 6px 10px;
    color: %(text)s; selection-background-color: %(accent)s; selection-color: %(auf_akzent)s; }
QLineEdit:hover, QPlainTextEdit:hover, QTextEdit:hover, QSpinBox:hover, QComboBox:hover { border-color: #4a4290; }
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: %(cyan)s; background: rgba(0, 20, 30, 210); }
QComboBox::drop-down { border: 0; width: 22px; }
QComboBox QAbstractItemView { background: %(panel2)s; color: %(text)s; border: 1px solid %(cyan)s; border-radius: 6px;
    selection-background-color: %(accent)s; selection-color: %(auf_akzent)s; outline: 0; padding: 3px; }
QCheckBox { spacing: 7px; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #4a4290; border-radius: 5px; background: %(eingabe)s; }
QCheckBox::indicator:hover { border-color: %(cyan)s; }
QCheckBox::indicator:checked { background: %(verlauf_orange)s; border-color: %(accent2)s; }

QTreeWidget, QListWidget, QTableWidget { background: transparent; border: 0; outline: 0; show-decoration-selected: 1; }
QTreeWidget::item { padding: 4px 3px; border-radius: 8px; }
QTreeWidget::item:hover { background: rgba(0, 240, 255, 24); }
QTreeWidget::item:selected { background: rgba(255, 138, 42, 55); color: #ffffff; border: 1px solid %(accent)s; }
QListWidget::item { border-radius: 12px; }
QListWidget::item:hover { background: rgba(0, 240, 255, 20); }
QListWidget::item:selected { background: rgba(255, 138, 42, 50); border: 2px solid %(accent)s; }
QTableWidget { gridline-color: %(linie_weich)s; }
QTableWidget::item { padding: 4px; border-bottom: 1px solid %(linie_weich)s; }
QHeaderView::section { background: transparent; color: %(cyan)s; border: 0; border-bottom: 1px solid %(linie_weich)s; padding: 4px 6px; text-align: left; }
QPlainTextEdit[rolle="baum"] { font-family: %(schrift_mono)s; font-size: 12px; background: rgba(5,4,16,200); %(r_karte2)s padding: 10px 14px; }

QProgressBar { background: rgba(255,255,255,18); border: 0; border-radius: 3px; max-height: 6px; min-height: 6px; text-align: center; color: transparent; }
QProgressBar::chunk { background: %(verlauf_balken)s; border-radius: 3px; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #3b3375, stop:1 #5a3a9a); border-radius: 4px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: %(cyan)s; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b3375, stop:1 #5a3a9a); border-radius: 4px; min-width: 28px; }
QScrollBar::handle:horizontal:hover { background: %(cyan)s; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollArea { border: 0; }
QSlider::groove:horizontal { height: 6px; background: rgba(255,255,255,24); border-radius: 3px; }
QSlider::sub-page:horizontal { background: %(verlauf_balken)s; border-radius: 3px; }
QSlider::handle:horizontal { background: %(accent2)s; border: 1px solid %(accent)s; width: 14px; height: 14px; margin: -5px 0; border-radius: 8px; }
QSlider::handle:horizontal:hover { background: %(cyan)s; border-color: %(cyan)s; }
QSplitter::handle { background: %(line)s; }
QLabel[rolle="fett"] { font-weight: 700; }
QLabel[rolle="titel_gross"] { font-family: %(schrift_kopf)s; font-size: 32px; font-weight: 700; color: #ffffff; }
QLabel[rolle="symbol_gross"] { font-size: 40px; border: 0; }
QLabel[rolle="durchgestrichen"] { text-decoration: line-through; color: %(dim)s; }
QLabel[rolle="bildflaeche"] { background: %(bild_dunkel)s; border: 1px solid %(line)s; border-radius: %(radius_klein)s; color: %(dim)s; }
QLabel[rolle="kachelbild"] { background: %(bild_dunkel)s; border-radius: %(radius_klein)s; font-size: 30px; }
QLabel[rolle="mono"] { font-family: %(schrift_mono)s; font-size: 12px; }
QLabel[rolle="punkt"] { border-radius: 4px; background: %(dim)s; }
QLabel[rolle="punkt"][farbe="ok"] { background: %(ok)s; } QLabel[rolle="punkt"][farbe="warn"] { background: %(warn)s; }
QLabel[rolle="punkt"][farbe="bad"] { background: %(bad)s; } QLabel[rolle="punkt"][farbe="blue"] { background: %(cyan)s; }
QLabel[rolle="statusetikett"] { font-size: 10px; padding: 0 7px; border-radius: 8px; background: %(line)s; color: #ffffff; }
QLabel[rolle="statusetikett"][st="neu"] { background: #16456e; } QLabel[rolle="statusetikett"][st="arbeit"] { background: #7a4a0c; }
QLabel[rolle="statusetikett"][st="abnahme"] { background: #7a2a78; } QLabel[rolle="statusetikett"][st="fertig"] { background: #14684a; }
QFrame[rolle="segmentrahmen"] { background: rgba(5,4,16,150); border: 1px solid %(line)s; border-radius: 14px; }
QFrame[rolle="leerbox"] { background: rgba(23,18,51,120); border: 1px dashed #4a4290; %(r_ablage)s }
QFrame[rolle="leerbox"] QLabel { border: 0; }
QListWidget#versionen { background: transparent; border-top: 1px solid %(line)s; }
QMenu { background: %(panel2)s; border: 1px solid %(cyan)s; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 6px 20px; border-radius: 6px; } QMenu::item:selected { background: %(accent)s; color: %(auf_akzent)s; }
"""


def qss() -> str:
    """Liefert das Stylesheet als Text."""
    return _QSS % {**FARBEN, **KONST}


def status_klasse(status: str) -> tuple[str, str]:
    """Ordnet einen Modellstatus einem Etikett (Text, Farbe) zu."""
    s = (status or "").lower()
    tabelle = {
        "neu": ("neu", "neu"), "eingang": ("neu", "neu"), "freigegeben": ("freigegeben", "neu"),
        "in_arbeit": ("in Arbeit", "arbeit"), "arbeit": ("in Arbeit", "arbeit"),
        "abnahme": ("Abnahme", "abnahme"), "zurueck": ("zurück", "arbeit"),
        "abgenommen": ("fertig", "fertig"), "bereitgestellt": ("fertig", "fertig"),
        "fertig": ("fertig", "fertig"), "uebernommen": ("übernommen", "neu"),
        "verworfen": ("verworfen", "neu"), "vorbereitet": ("vorbereitet", "neu"),
    }
    text, farbe = tabelle.get(s, (s or "–", "neu"))
    return text, STATUS_FARBEN[farbe]
