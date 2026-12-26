"""Papierkorb in der Oberfläche: „In den Papierkorb …“ (Rechtsklick), Rückfrage, Toast mit „Rückgängig“
und eine kleine Ansicht zum Zurückholen und endgültigen Leeren.

Gelöscht wird hier nie etwas: Der Kern (core/dienste/papierkorb.py) verschiebt die Ordner nur.
Erst „Endgültig löschen“ in der Papierkorb-Ansicht entfernt Dateien wirklich – mit eigener Rückfrage.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QScrollArea, QVBoxLayout, QWidget

from app import kern
from app.theme import FARBEN, etikett_stil
from app.ui import hovercard
from app.ui.bausteine import knopf, label
from app.ui.dialoge import _Dialog

ART = {   # Symbol, Wort im Satz, Wort als Etikett
    "projekt": ("📂", "das Projekt", "Projekt"),
    "bereich": ("🧱", "den Bereich", "Bereich"),
    "modell": ("🧊", "das Modell", "Modell"),
    "version": ("🕘", "die Version", "Version"),
    "sicherung": ("💾", "die Sicherung", "Sicherung"),   # VS1: Kopie vor bewusstem Überschreiben einer Version
}


def _kern():
    """Der Papierkorb-Baustein des Kerns (direkt, damit wir „Blockiert“ von anderen Fehlern unterscheiden)."""
    return kern.modul("papierkorb")


def _mehrzahl(n: int, eins: str, viele: str) -> str:
    return f"{n} {eins if n == 1 else viele}"


def umfang_text(info: dict) -> str:
    """„3 Versionen · 12,4 MB“ – was mit in den Papierkorb wandert."""
    pk = _kern()
    teile = []
    if info.get("art") in ("projekt", "bereich") and info.get("modelle"):
        teile.append(_mehrzahl(info["modelle"], "Modell", "Modelle"))
    if info.get("art") not in ("version", "sicherung"):
        teile.append(_mehrzahl(info.get("versionen", 0), "Version", "Versionen"))
    teile.append(pk.groesse_text(info.get("groesse_bytes", 0)) if pk else "")
    return ", ".join(t for t in teile if t)


# ---------------------------------------------------------------------------------------------- Rückfrage
class Rueckfrage(_Dialog):
    """Ruhige Rückfrage im Programm-Stil. Standard ist „Behalten“ (Enter löscht nicht aus Versehen)."""

    def __init__(self, parent, titel: str, text: str, ja: str, gefahr=False, zusatz=""):
        super().__init__(parent, titel, 460)
        t = label(text, "text", wort=True)
        t.setTextFormat(Qt.RichText)
        self.l.addWidget(t)
        if zusatz:
            z = label(zusatz, "dim", wort=True)
            self.l.addWidget(z)
        self.l.addSpacing(8)
        h = QHBoxLayout()
        h.addStretch(1)
        self.b_nein = knopf("Behalten", "leise", self.reject)
        self.b_ja = knopf(ja, "gefahr" if gefahr else "primaer", self.accept)
        self.b_nein.setDefault(True)
        self.b_nein.setAutoDefault(True)
        self.b_ja.setAutoDefault(False)
        h.addWidget(self.b_nein)
        h.addWidget(self.b_ja)
        self.l.addLayout(h)


def bestaetigen(parent, titel: str, text: str, ja: str, gefahr=False, zusatz="") -> bool:
    """Eigene Funktion, damit Tests die Rückfrage ersetzen können."""
    return Rueckfrage(parent, titel, text, ja, gefahr, zusatz).exec() == _Dialog.Accepted


# ---------------------------------------------------------------------------------------------- Löschen / Zurückholen
def _melde(fenster, text, art=None, knopf_=None):
    m = getattr(fenster, "melde", None)
    if callable(m):
        m(text, art, knopf_)
    else:
        k = getattr(fenster, "kontext", None)
        if k is not None:
            k.meldung.emit(text)


def _nach_aenderung(fenster, kontext, meta: dict, geloescht: bool):
    """Auswahl und Listen nachziehen, damit nichts mehr auf den verschobenen Ordner zeigt."""
    if geloescht:
        art, pid = meta.get("art"), meta.get("projekt")
        if art == "projekt" and kontext.projekt == pid:
            rest = [p["id"] for p in kern.wert("projekte.liste", standard=[]) if p["id"] != pid]
            kontext.projekt = ""                      # direkt leeren, dann sauber neu setzen
            kontext.setze_projekt(rest[0] if rest else "")
            if not rest:
                kontext.projekt_geaendert.emit("")
                kontext.auswahl_geaendert.emit()
        elif kontext.projekt == pid:
            weg_b = art == "bereich" and kontext.bereich == meta.get("bereich")
            weg_m = art == "modell" and kontext.bereich == meta.get("bereich") and kontext.modell == meta.get("modell")
            weg_v = art == "version" and kontext.modell == meta.get("modell") and kontext.version == meta.get("version")
            if weg_b or weg_m:
                kontext.waehle("", "", None)
            elif weg_v:
                rest = kern.wert("projekte.versionen_liste", kontext.modell_dir(), standard=[]) if kontext.modell_dir() else []
                kontext.waehle(kontext.bereich, kontext.modell, rest[-1] if rest else None)
    f = getattr(fenster, "aktualisiere_projektliste", None)
    if callable(f):
        f()
    kontext.aktualisieren()


def in_papierkorb(fenster, kontext, projekt: str, bereich=None, modell=None, version=None, fragen=True) -> dict | None:
    """Fragt nach (mit Umfang und Größe), verschiebt in den Papierkorb und zeigt einen Toast mit „Rückgängig“.
    Gibt den Papierkorb-Eintrag zurück oder None (abgebrochen/blockiert)."""
    pk = _kern()
    if pk is None:
        _melde(fenster, "Den Papierkorb gibt es in dieser Fassung noch nicht.", "warn")
        return None
    jobs = list(getattr(kontext, "jobs", {}).values())
    try:
        info = pk.vorschau(projekt, bereich, modell, version)
    except (FileNotFoundError, ValueError) as e:
        _melde(fenster, f"Nicht gefunden: {e}", "fehler")
        return None
    if pk.blockierende_jobs(projekt, bereich, modell, version, jobs):
        _melde(fenster, f"„{info['name']}“ wird gerade bearbeitet – erst wenn der Auftrag fertig ist, kann es in den Papierkorb.", "warn")
        return None
    sym, satz, _ = ART[info["art"]]
    if fragen:
        zusatz = "Du kannst es im Papierkorb jederzeit zurückholen."
        if info.get("auftraege"):
            zusatz = (f"{_mehrzahl(len(info['auftraege']), 'Auftrag', 'Aufträge')} dazu wird auf „verworfen“ gesetzt. "
                      "Beim Zurückholen bekommen sie ihren alten Stand wieder.")
        if not bestaetigen(fenster, "In den Papierkorb?",
                           f"{sym} <b>{info['name']}</b> – {umfang_text(info)}<br>{satz.capitalize()} wandert in den Papierkorb.",
                           "In den Papierkorb", gefahr=True, zusatz=zusatz):
            return None
    try:
        meta = pk.loeschen(projekt, bereich, modell, version, jobs=jobs)
    except pk.Blockiert as e:
        _melde(fenster, str(e), "warn")
        return None
    except Exception as e:  # noqa: BLE001
        _melde(fenster, f"Konnte nicht in den Papierkorb legen: {e}", "fehler")
        return None
    _nach_aenderung(fenster, kontext, meta, True)
    _melde(fenster, f"🗑 „{meta['name']}“ liegt im Papierkorb.", "info",
           ("Rückgängig", lambda e=meta["eintrag"]: zurueckholen(fenster, kontext, e)))
    return meta


def zurueckholen(fenster, kontext, eintrag: str) -> dict | None:
    pk = _kern()
    if pk is None:
        return None
    try:
        meta = pk.wiederherstellen(eintrag)
    except pk.Blockiert as e:
        _melde(fenster, str(e), "warn")
        return None
    except FileNotFoundError:
        _melde(fenster, "Das liegt nicht mehr im Papierkorb.", "warn")
        return None
    _nach_aenderung(fenster, kontext, meta, False)
    _melde(fenster, f"↺ „{meta['name']}“ ist wieder da.", "ok")
    return meta


# ---------------------------------------------------------------------------------------------- Rechtsklick
def menue_eintrag(menu: QMenu, fenster, kontext, projekt, bereich=None, modell=None, version=None, text="In den Papierkorb …"):
    a = menu.addAction(f"🗑  {text}")
    a.triggered.connect(lambda: in_papierkorb(fenster, kontext, projekt, bereich, modell, version))
    return a


def ziel_aus_pfad(projekt: str, pfad) -> dict | None:
    """Ordner aus „Projekt & Dateien“ → {bereich, modell, version}; None, wenn der Ordner kein löschbares Ziel ist."""
    wurzel = kern.projekt_dir(projekt)
    if wurzel is None:
        return None
    try:
        teile = Path(pfad).resolve().relative_to(wurzel.resolve()).parts
    except ValueError:
        return None
    if not teile:
        return {}
    if teile[0] != "bereiche" or len(teile) == 1:
        return None
    b = teile[1]
    if len(teile) == 2:
        return {"bereich": b}
    if not (wurzel / "bereiche" / b / teile[2] / "modell.json").is_file():
        return None
    m = teile[2]
    if len(teile) == 3:
        return {"bereich": b, "modell": m}
    if len(teile) == 5 and teile[3] == "versionen" and teile[4][1:].isdigit() and teile[4].startswith("v"):
        return {"bereich": b, "modell": m, "version": int(teile[4][1:])}
    return None


# ---------------------------------------------------------------------------------------------- Papierkorb-Ansicht
def _wann(text: str) -> str:
    try:
        t = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return text or ""
    heute = datetime.now(t.tzinfo).date()
    if t.date() == heute:
        return f"heute, {t:%H:%M}"
    if (heute - t.date()).days == 1:
        return f"gestern, {t:%H:%M}"
    return f"{t:%d.%m.%Y}"


class _Zeile(QFrame):
    def __init__(self, dialog, meta: dict):
        super().__init__()
        self.meta = meta
        self.setObjectName("korb_zeile")
        self.setStyleSheet(f"#korb_zeile {{ background: {FARBEN['panel2']}; border: 1px solid {FARBEN['line']}; border-radius: 14px; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 10, 10, 10)
        h.setSpacing(12)
        sym, _, wort = ART.get(meta.get("art"), ("•", "", meta.get("art", "")))
        s = QLabel(sym)
        s.setStyleSheet("font-size: 24px; background: transparent;")
        h.addWidget(s)
        v = QVBoxLayout()
        v.setSpacing(2)
        n = label(meta.get("name", meta.get("eintrag", "")), "h3")
        v.addWidget(n)
        info = {"art": meta.get("art"), "versionen": meta.get("versionen", 0), "modelle": meta.get("modelle", 0),
                "groesse_bytes": meta.get("groesse_bytes", 0)}
        wo = meta.get("projekt", "")
        v.addWidget(label(f"{umfang_text(info)} · gelöscht {_wann(meta.get('geloescht', ''))}" + (f" · aus {wo}" if wo and meta.get("art") != "projekt" else ""), "dim", wort=True))
        h.addLayout(v, 1)
        et = QLabel(wort)
        et.setProperty("rolle", "statusetikett")
        et.setStyleSheet(etikett_stil(FARBEN["cyan"]))
        et.setFixedHeight(26)
        h.addWidget(et, 0, Qt.AlignVCenter)
        self.b_zurueck = knopf("↺ Zurückholen", "primaer", lambda: dialog.zurueck(meta["eintrag"]))
        hovercard.karte(self.b_zurueck, "Zurückholen", "Legt es wieder an seinen alten Platz – mit allen Versionen. "
                                                       "Aufträge bekommen ihren alten Stand zurück.")
        self.b_weg = knopf("✕ Löschen", "gefahr", lambda: dialog.weg(meta["eintrag"]))
        hovercard.karte(self.b_weg, "Endgültig löschen", "Löscht die Dateien wirklich von der Platte. Das lässt sich nicht rückgängig machen.")
        h.addWidget(self.b_zurueck)
        h.addWidget(self.b_weg)


class PapierkorbDialog(_Dialog):
    """Alles, was im Papierkorb liegt: einzeln zurückholen oder endgültig löschen, oder alles leeren."""

    def __init__(self, fenster, kontext):
        super().__init__(fenster, "🗑 Papierkorb", 720)
        self.fenster, self.kontext = fenster, kontext
        self.setMinimumHeight(460)
        self.unter = label("Hier landet alles, was du gelöscht hast. Nichts ist weg, bis du es hier endgültig löschst.", "dim", wort=True)
        self.l.addWidget(self.unter)
        self.flaeche = QScrollArea()
        self.flaeche.setWidgetResizable(True)
        self.flaeche.setFrameShape(QFrame.NoFrame)
        self.flaeche.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.flaeche.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.innen = QWidget()
        self.liste_l = QVBoxLayout(self.innen)
        self.liste_l.setContentsMargins(0, 6, 4, 6)
        self.liste_l.setSpacing(8)
        self.flaeche.setWidget(self.innen)
        self.l.addWidget(self.flaeche, 1)
        fuss = QHBoxLayout()
        self.summe = label("", "dim")
        fuss.addWidget(self.summe, 1)
        self.b_leeren = knopf("Papierkorb leeren …", "gefahr", self.leeren)
        hovercard.karte(self.b_leeren, "Papierkorb leeren", "Löscht alles im Papierkorb endgültig von der Platte. Vorher fragt das Programm noch einmal nach.")
        fuss.addWidget(self.b_leeren)
        fuss.addWidget(knopf("Schließen", "leise", self.accept))
        self.l.addLayout(fuss)
        self.zeilen: list[_Zeile] = []
        self.neu()

    def eintraege(self) -> list[dict]:
        pk = _kern()
        return pk.liste() if pk else []

    def neu(self):
        while self.liste_l.count():
            it = self.liste_l.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.zeilen = []
        alle = self.eintraege()
        for m in alle:
            z = _Zeile(self, m)
            self.zeilen.append(z)
            self.liste_l.addWidget(z)
        if not alle:
            leer = QWidget()
            v = QVBoxLayout(leer)
            v.setContentsMargins(0, 40, 0, 40)
            s = QLabel("🗑")
            s.setAlignment(Qt.AlignCenter)
            s.setStyleSheet("font-size: 54px; background: transparent;")
            v.addWidget(s)
            t = label("Der Papierkorb ist leer", "h2")
            t.setAlignment(Qt.AlignCenter)
            v.addWidget(t)
            u = label("Rechtsklick auf ein Modell, einen Bereich oder ein Projekt im Baum → „In den Papierkorb …“.", "dim", wort=True)
            u.setAlignment(Qt.AlignCenter)
            v.addWidget(u)
            self.liste_l.addWidget(leer)
        self.liste_l.addStretch(1)
        pk = _kern()
        gesamt = sum(m.get("groesse_bytes", 0) for m in alle)
        self.summe.setText(f"{_mehrzahl(len(alle), 'Eintrag', 'Einträge')}, zusammen {pk.groesse_text(gesamt)}" if alle and pk else "")
        self.b_leeren.setEnabled(bool(alle))

    def zurueck(self, eintrag: str):
        zurueckholen(self.fenster, self.kontext, eintrag)
        self.neu()

    def weg(self, eintrag: str):
        m = next((x for x in self.eintraege() if x.get("eintrag") == eintrag), None)
        if not m:
            return
        if not bestaetigen(self, "Endgültig löschen?", f"<b>{m.get('name', eintrag)}</b> wird wirklich von der Platte gelöscht.",
                           "Endgültig löschen", gefahr=True, zusatz="Das lässt sich nicht rückgängig machen."):
            return
        _kern().endgueltig_leeren(eintrag)
        _melde(self.fenster, f"„{m.get('name', eintrag)}“ ist endgültig gelöscht.", "info")
        self.neu()

    def leeren(self):
        alle = self.eintraege()
        if not alle:
            return
        pk = _kern()
        gesamt = pk.groesse_text(sum(m.get("groesse_bytes", 0) for m in alle))
        if not bestaetigen(self, "Papierkorb leeren?", f"{_mehrzahl(len(alle), 'Eintrag wird', 'Einträge werden')} ({gesamt}) wirklich von der Platte gelöscht.",
                           "Alles endgültig löschen", gefahr=True, zusatz="Das lässt sich nicht rückgängig machen."):
            return
        n = pk.endgueltig_leeren()
        _melde(self.fenster, f"Papierkorb geleert – {_mehrzahl(n, 'Eintrag', 'Einträge')} gelöscht.", "info")
        self.neu()
