"""Kleine Dialoge der Ton-Welt: neuer Ton-Auftrag, Datei übernehmen, Freigabe einer Stimme."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QVBoxLayout)

from app import kern
from app.ui.bausteine import label, mit_mikro, textfeld

ARTEN = [("sfx", "💥 Geräusch"), ("stimme", "🗣️ Stimme"), ("ambiente", "🌲 Ambiente"), ("musik", "🎵 Musik")]


def _art_combo(start="sfx") -> QComboBox:
    c = QComboBox()
    for k, t in ARTEN:
        c.addItem(t, k)
    c.setCurrentIndex(max(0, c.findData(start)))
    return c


def _klassen_combo(art: str) -> QComboBox:
    from core.dienste import ton
    c = QComboBox()
    for k, v in ton.KLASSEN.items():
        c.addItem(v["text"], k)
    c.setCurrentIndex(max(0, c.findData(ton.KLASSE_STANDARD.get(art, "sfx_kurz"))))
    return c


class _Basis(QDialog):
    def __init__(self, eltern, titel: str):
        super().__init__(eltern)
        self.setWindowTitle(titel)
        self.setMinimumWidth(520)
        self.lay = QVBoxLayout(self)
        self.form = QFormLayout()
        self.lay.addLayout(self.form)
        self.fehler = label("", "warn", wort=True)
        self.fehler.hide()

    def _knoepfe(self, ok_text: str):
        self.lay.addWidget(self.fehler)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(ok_text)
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self._pruefen)
        bb.rejected.connect(self.reject)
        self.lay.addWidget(bb)

    def melde(self, text: str):
        self.fehler.setText(text)
        self.fehler.show()

    def _pruefen(self):
        self.accept()


class AuftragDialog(_Basis):
    """Neuer Ton-Auftrag: was soll entstehen (Text), Art, optional Bezug zu einem 3D-Modell und Clip."""

    def __init__(self, eltern, kontext, art="sfx"):
        super().__init__(eltern, "Neuer Ton-Auftrag")
        self.titel = QLineEdit()
        self.titel.setPlaceholderText("z. B. „Rostige Stahltür öffnet“")
        self.art = _art_combo(art)
        self.text = textfeld(hoehe=90, platzhalter="Wie soll es klingen? Länge, Stimmung, Material … (oder einsprechen)")
        self.modell = QComboBox()
        self.modell.addItem("– kein Modell –", "")
        for _b, bname, mid, m in kontext.modelle_flach():
            self.modell.addItem(f"{m.get('name', mid)} ({bname})", mid)
        self.clip = QLineEdit()
        self.clip.setPlaceholderText("Clip, z. B. „Oeffnen“ (optional)")
        self.form.addRow("Titel", self.titel)
        self.form.addRow("Art", self.art)
        self.form.addRow("Beschreibung", mit_mikro(self.text))
        self.form.addRow("Gehört zu Modell", self.modell)
        self.form.addRow("Clip", self.clip)
        self.lay.addWidget(label("Der Auftrag landet bei der KI wie beim 3D-Modell. Geräusche und Ambiente kann sie mit "
                                 "Stable Audio erzeugen – oder du klickst in der Übersicht beim Auftrag auf „🎲 Erzeugen“.",
                                 "klein", wort=True))
        self._knoepfe("Auftrag anlegen")

    def _pruefen(self):
        if not self.titel.text().strip():
            self.melde("Gib dem Auftrag einen Titel.")
            return
        self.accept()

    def daten(self) -> dict:
        bezug = {k: v for k, v in (("modell", self.modell.currentData()), ("clip", self.clip.text().strip())) if v}
        return {"titel": self.titel.text().strip(), "art": self.art.currentData(),
                "beschreibung": self.text.toPlainText().strip(), **({"bezug": bezug} if bezug else {})}


class DateiDialog(_Basis):
    """Tondatei übernehmen: Name, Art, Lautheitsklasse; Lizenz bzw. Quelle (Pflicht bei Musik)."""

    def __init__(self, eltern, datei: str, art="sfx"):
        super().__init__(eltern, "Tondatei übernehmen")
        from pathlib import Path
        self.datei = datei
        self.name = QLineEdit(Path(datei).stem)
        self.art = _art_combo(art)
        self.klasse = _klassen_combo(art)
        self.art.currentIndexChanged.connect(self._art)
        self.lizenz = QLineEdit()
        self.lizenz.setPlaceholderText("z. B. „eigene Aufnahme“, „CC0 – freesound.org/…“")
        self.gruppe = QLineEdit()
        self.gruppe.setPlaceholderText("Gruppe für den Spielpfad, z. B. „tueren“ (optional)")
        self.aktion = QLineEdit()
        self.aktion.setPlaceholderText("Aktion, z. B. „oeffnen“ (optional)")
        self.form.addRow("Datei", label(Path(datei).name, "dim"))
        self.form.addRow("Name", self.name)
        self.form.addRow("Art", self.art)
        self.form.addRow("Lautheit", self.klasse)
        self.form.addRow("Lizenz / Quelle", self.lizenz)
        self.form.addRow("Gruppe", self.gruppe)
        self.form.addRow("Aktion", self.aktion)
        self._knoepfe("Übernehmen")

    def _art(self):
        from core.dienste import ton
        self.klasse.setCurrentIndex(max(0, self.klasse.findData(ton.KLASSE_STANDARD.get(self.art.currentData(), "sfx_kurz"))))

    def _pruefen(self):
        if self.art.currentData() == "musik" and not self.lizenz.text().strip():
            self.melde("Bei Musik ist Lizenz bzw. Quelle Pflicht.")
            return
        self.accept()

    def daten(self) -> dict:
        d = {"name": self.name.text().strip() or "Ton", "art": self.art.currentData(), "klasse": self.klasse.currentData()}
        for k, w in (("lizenz", self.lizenz), ("gruppe", self.gruppe), ("aktion", self.aktion)):
            if w.text().strip():
                d[k] = w.text().strip()
        return d


class FreigabeDialog(_Basis):
    """Freigabe der sprechenden Person (Pflicht für die Lieferung von Stimmen)."""

    def __init__(self, eltern, alt: dict | None = None):
        super().__init__(eltern, "Freigabe der Stimme")
        alt = alt or {}
        self.person = QLineEdit(alt.get("person", ""))
        self.person.setPlaceholderText("Wer spricht? (Name oder Kürzel)")
        self.einwilligung = QCheckBox("Die Person ist einverstanden, dass ihre Aufnahme im Projekt verwendet wird")
        self.einwilligung.setChecked(alt.get("einwilligung") is True)
        self.umwandlung = QCheckBox("… und dass die Stimme verfremdet bzw. umgewandelt werden darf")
        self.umwandlung.setChecked(bool(alt.get("umwandlung")))
        self.verwendung = QLineEdit(", ".join(alt.get("verwendung") or ["Spiel"]))
        self.form.addRow("Person", self.person)
        self.form.addRow("", self.einwilligung)
        self.form.addRow("", self.umwandlung)
        self.form.addRow("Verwendung", self.verwendung)
        self._knoepfe("Freigabe speichern")

    def _pruefen(self):
        if not self.person.text().strip() or not self.einwilligung.isChecked():
            self.melde("Name und Einwilligung sind Pflicht.")
            return
        self.accept()

    def daten(self) -> dict:
        from app.ui.ton import aufnahme_datum
        return {"person": self.person.text().strip(), "einwilligung": True, "umwandlung": self.umwandlung.isChecked(),
                "verwendung": [x.strip() for x in self.verwendung.text().split(",") if x.strip()],
                "datum": aufnahme_datum()}


def modell_liste(kontext) -> list:
    return [(mid, m.get("name", mid)) for _b, _bn, mid, m in kontext.modelle_flach()] if kontext.projekt else []


def projekt_fehlt(fenster) -> bool:
    if not fenster.kontext.projekt:
        fenster.melde("Wähl oben zuerst ein Projekt.", "warn")
        return True
    return False


def ton_rufe(pfad: str, *args, **kw):
    return kern.rufe("ton." + pfad, *args, **kw)
