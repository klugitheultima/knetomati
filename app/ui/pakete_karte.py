"""Karte „Lieferungen als Paket“ für „Projekt & Dateien“: Lieferliste, ZIP-Export (einzeln, markierte, alle bereitgestellten),
Paket prüfen und die Einstellung „ZIP beim Bereitstellen automatisch erzeugen“. Kern: core/dienste/pakete.py."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFileDialog, QHeaderView, QMenu, QTableWidget, QTableWidgetItem, QWidget

from app import kern
from app.hintergrund import Hintergrund
from app.ui.bausteine import h2, karte, knopf, label, zeile


def _mb(n: int) -> str:
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{n / 1024:.0f} KB"


def ergebnis_text(erg) -> tuple[str, bool]:
    """Kurztext für das Ergebnis von pakete.paket_pruefen."""
    if not isinstance(erg, dict):
        return str(erg), False
    if erg.get("ok"):
        n = sum(p.get("dateien", 0) for p in erg.get("pakete", []))
        art = "Sammelpaket" if erg.get("art") == "sammlung" else "Paket"
        return (f"✓ {art} „{erg.get('datei')}“ in Ordnung: {len(erg.get('pakete', []))} Lieferung(en), {n} Dateien, "
                "alle Prüfsummen stimmen."), True
    fehler = list(erg.get("fehler", []))
    for p in erg.get("pakete", []):
        fehler += [f"{p.get('ordner')}: {f}" for f in p.get("fehler", [])]
    rest = f" (+{len(fehler) - 5} weitere)" if len(fehler) > 5 else ""
    return f"✗ „{erg.get('datei')}“ hat Fehler: " + "; ".join(fehler[:5]) + rest, False


def exportieren_dialog(eltern: QWidget, projekt: str, auswahl, sammel: bool, hg: Hintergrund, meld) -> None:
    """Zielordner wählen und Pakete im Hintergrund exportieren; ``meld(text, ok)`` meldet das Ergebnis."""
    start = str(Path.home())
    ordner = QFileDialog.getExistingDirectory(eltern, "Zielordner für die Pakete wählen", start)
    if not ordner:
        return
    meld("Pakete werden gepackt …", True)

    def fertig(ok, res):
        if ok and isinstance(res, tuple):
            ok, res = res
        if not ok:
            meld(f"Export ging nicht: {res}", False)
            return
        n = len(res.get("pakete", []))
        if res.get("sammel"):
            meld(f"📦 Sammelpaket mit {n} Lieferung(en) gespeichert: {Path(res['dateien'][0]).name} in {ordner}", True)
        else:
            meld(f"📦 {n} Paket(e) gespeichert in {ordner}", True)
    hg.starte(kern.rufe, "pakete.pakete_exportieren", auswahl, ordner, projekt=projekt, sammel=sammel, fertig=fertig)


class PaketKarte(QWidget):
    """Wird von ProjektAnsicht in die rechte Spalte gesetzt (``self.rahmen``)."""

    def __init__(self, kontext):
        super().__init__()
        self.kontext = kontext
        self.hg = Hintergrund(self)
        self._liste: list[dict] = []
        self.rahmen = karte()
        lay = self.rahmen.layout()
        self.titel = h2("Lieferungen als Paket")
        lay.addWidget(self.titel)
        lay.addWidget(label("Jede Lieferung (Modell, Detailstufen, Varianten, Beilagen, Vorschau, Prüfsummen) lässt sich als eine "
                            "ZIP-Datei mit Paketbeschreibung (paket.json) mitnehmen. Kreuze an, was du exportieren willst.",
                            "klein", wort=True))
        self.tab = QTableWidget(0, 4)
        self.tab.setHorizontalHeaderLabels(["", "Lieferung", "GLB", "Paket"])
        self.tab.verticalHeader().hide()
        self.tab.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tab.setColumnWidth(0, 30)
        self.tab.setMinimumHeight(150)
        self.tab.setSelectionMode(QTableWidget.NoSelection)
        lay.addWidget(self.tab)
        self.b_export = knopf("📦 Als Paket exportieren …", "primaer", self._export_menue,
                              tip="Einzeln, die markierten oder alle bereitgestellten (neueste Version je Modell) – "
                                  "je ein ZIP oder alles in einem Sammel-ZIP.")
        self.b_pruefen = knopf("🔍 Paket prüfen …", klick=self._pruefen, tip="Prüft ein Paket-ZIP: Vollständigkeit und Prüfsummen.")
        lay.addWidget(zeile(self.b_export, self.b_pruefen, "|"))
        self.auto = QCheckBox("ZIP beim Bereitstellen automatisch erzeugen (liegt neben der Lieferung)")
        self.auto.toggled.connect(self._auto_setzen)
        lay.addWidget(self.auto)
        self.status = label("", "dim", wort=True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.status)

    # ---------- Anzeige ----------
    def neu(self):
        k = self.kontext
        self.rahmen.setVisible(bool(k.projekt))
        self.tab.setRowCount(0)
        if not k.projekt:
            self._liste = []
            return
        self._liste = kern.wert("pakete.liste", k.projekt, standard=[]) or []
        self.titel.setText(f"Lieferungen als Paket · {len(self._liste)}")
        self.tab.setRowCount(len(self._liste))
        for i, e in enumerate(self._liste):
            self.tab.setCellWidget(i, 0, QCheckBox())
            name = QTableWidgetItem(e["name"] + ("" if e.get("neueste") else "  (ältere Version)"))
            name.setData(Qt.UserRole, e["name"])
            self.tab.setItem(i, 1, name)
            self.tab.setItem(i, 2, QTableWidgetItem(_mb(e.get("groesse", 0))))
            self.tab.setItem(i, 3, QTableWidgetItem(("✓ " + _mb(e["paket_groesse"])) if e.get("aktuell")
                                                    else ("veraltet" if e.get("paket") else "–")))
        self.b_export.setEnabled(bool(self._liste))
        self.auto.blockSignals(True)
        self.auto.setChecked(bool(kern.wert("pakete.automatisch", k.projekt, standard=True)))
        self.auto.blockSignals(False)

    def markierte(self) -> list[str]:
        return [self._liste[i]["name"] for i in range(self.tab.rowCount())
                if self.tab.cellWidget(i, 0) is not None and self.tab.cellWidget(i, 0).isChecked()]

    def _meld(self, text: str, ok=True):
        self.status.setText(text)
        self.status.setProperty("rolle", "ok" if ok else "warn")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.kontext.meldung.emit(text)
        self.neu()

    # ---------- Aktionen ----------
    def _export_menue(self):
        m = QMenu(self.b_export)
        mark = self.markierte()
        n_alle = len({e["modell"] for e in self._liste})
        a1 = m.addAction(f"Markierte exportieren – je ein ZIP ({len(mark)})")
        a2 = m.addAction(f"Markierte als ein Sammel-ZIP ({len(mark)})")
        for a in (a1, a2):
            a.setEnabled(bool(mark))
        m.addSeparator()
        a3 = m.addAction(f"Alle bereitgestellten, neueste Version je Modell – je ein ZIP ({n_alle})")
        a4 = m.addAction(f"Alle bereitgestellten als ein Sammel-ZIP ({n_alle})")
        a1.triggered.connect(lambda: self.exportieren(mark, False))
        a2.triggered.connect(lambda: self.exportieren(mark, True))
        a3.triggered.connect(lambda: self.exportieren("alle", False))
        a4.triggered.connect(lambda: self.exportieren("alle", True))
        m.exec(self.b_export.mapToGlobal(self.b_export.rect().bottomLeft()))

    def exportieren(self, auswahl, sammel: bool):
        if self.kontext.projekt:
            exportieren_dialog(self, self.kontext.projekt, auswahl, sammel, self.hg, self._meld)

    def _pruefen(self):
        pd = kern.projekt_dir(self.kontext.projekt) if self.kontext.projekt else None
        start = str(pd / "lieferungen") if pd else str(Path.home())
        datei, _ = QFileDialog.getOpenFileName(self, "Paket prüfen", start, "ZIP-Pakete (*.zip)")
        if datei:
            self.pruefen(datei)

    def pruefen(self, datei: str):
        def fertig(ok, res):
            if ok and isinstance(res, tuple):
                ok, res = res
            text, gut = ergebnis_text(res) if ok else (f"Prüfen ging nicht: {res}", False)
            self._meld(text, gut)
        self.hg.starte(kern.rufe, "pakete.paket_pruefen", datei, fertig=fertig)

    def _auto_setzen(self, an: bool):
        if self.kontext.projekt:
            ok, w = kern.rufe("pakete.automatisch_setzen", self.kontext.projekt, an)
            self.status.setText(("Neue Lieferungen bekommen automatisch ein ZIP." if an else
                                 "Neue Lieferungen bekommen kein automatisches ZIP mehr (Export geht weiterhin).")
                                if ok else f"Einstellung nicht gespeichert: {w}")
