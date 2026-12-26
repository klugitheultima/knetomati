"""Zeigt den Fortschritt des laufenden Warteschlangen-Auftrags (Werkstatt, Fußzeile)."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QFrame

from app.ui.bausteine import label
from app.ui.deko import Flaeche, glow

AKTIV = ("wartend", "laeuft", "wartet_gpu")


def job_titel(job: dict) -> str:
    d = job.get("daten", {})
    return {"kneten": "Kneten", "reduzieren": "Reduzieren", "anpassen": "Anpassen", "materialien": "Materialien",
            "vorschau": "Vorschau", "ton": "Geräusch erzeugen"}.get(job.get("art"), job.get("art", "Auftrag")) + (
        f" – {d.get('name') or d['modell']}" if d.get("modell") else "")


class JobAnzeige(Flaeche):
    """Karte mit Text + Balken; versteckt sich, wenn nichts läuft."""

    def __init__(self, kontext, kompakt=False):
        super().__init__("karte")
        self.setObjectName("jobanzeige")
        self.kontext = kontext
        l = QVBoxLayout(self)
        l.setContentsMargins(18, 12, 18, 12)
        l.setSpacing(4)
        self.titel = label("", "h2")
        self.text = label("", "dim", wort=True)
        self.balken = QProgressBar()
        self.balken.setRange(0, 1000)
        glow(self.balken, "#ff2bd6", 14, 0.7)
        l.addWidget(self.titel)
        l.addWidget(self.text)
        l.addWidget(self.balken)
        self.hide()
        kontext.job_ereignis.connect(self._ereignis)
        self._letzte_fehler = None

    def _ereignis(self, e: dict):
        self.aktualisieren()

    def aktuell(self):
        jobs = [j for j in self.kontext.jobs.values() if j.get("status") in AKTIV]
        if jobs:
            laeuft = [j for j in jobs if j["status"] != "wartend"]
            return (laeuft or jobs)[0], len(jobs)
        return None, 0

    def aktualisieren(self):
        job, n = self.aktuell()
        if job:
            self.titel.setText("⏳ " + job_titel(job) + (f"  (+{n - 1} wartend)" if n > 1 else ""))
            self.text.setText(job.get("meldung", ""))
            self.balken.setValue(int(float(job.get("anteil", 0)) * 1000))
            self.show()
            return
        fehler = [j for j in self.kontext.jobs.values() if j.get("status") == "fehler"]
        if fehler:
            self.titel.setText("⚠ Fehler bei " + job_titel(fehler[-1]))
            self.text.setText(fehler[-1].get("meldung", ""))
            self.balken.setValue(0)
            self.show()
        else:
            self.hide()
