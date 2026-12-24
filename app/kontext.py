"""Gemeinsamer Zustand der Oberfläche: aktives Projekt, Auswahl im Baum, Daten-Zugriff."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from app import kern


class Kontext(QObject):
    projekt_geaendert = Signal(str)
    auswahl_geaendert = Signal()          # Bereich/Modell/Version
    daten_geaendert = Signal()            # Baum/Aufträge neu laden
    meldung = Signal(str)                 # Kurzmeldung für die Fußzeile / Hinweise
    gehe_zu = Signal(str)                 # Ansicht wechseln
    status_neu = Signal(dict)             # GPU/ComfyUI/Platte (alle paar Sekunden)
    job_ereignis = Signal(dict)           # Ereignis der Warteschlange (im GUI-Thread)
    chat_gesendet = Signal(dict)          # Wünsche aus „Nachbessern“ stehen im Chat (bezug) – Chat-Leiste klappt auf

    def __init__(self):
        super().__init__()
        self.projekt: str = ""
        self.bereich: str = ""
        self.modell: str = ""
        self.version: int | None = None
        self.warteschlange = None          # wird vom Hauptfenster gesetzt
        self.status: dict = {}             # letzter GPU-/System-Status
        self.schnell_modelle: set = set()   # (projekt, modell) aus dem Schnellstart: danach zur 3D-Ansicht
        self.jobs: dict[str, dict] = {}    # job_id -> letztes Ereignis
        # (projekt, bereich, modell, version), die per „Nachbessern“ weggeschickt wurden: warten nicht mehr auf Timo,
        # bis eine neue Version kommt (die hat eine andere Nummer und taucht dann wieder unter „Wartet auf dich“ auf)
        self.weggeschickt: set[tuple] = set()

    # ---------- Auswahl ----------
    def setze_projekt(self, pid: str):
        if pid != self.projekt:
            self.projekt, self.bereich, self.modell, self.version = pid, "", "", None
            self.projekt_geaendert.emit(pid)
            self.auswahl_geaendert.emit()

    def waehle(self, bereich="", modell="", version=None):
        self.bereich, self.modell, self.version = bereich, modell, version
        self.auswahl_geaendert.emit()

    def aktualisieren(self):
        self.daten_geaendert.emit()

    # ---------- Pfade ----------
    def modell_dir(self) -> Path | None:
        if not (self.projekt and self.bereich and self.modell):
            return None
        ok, p = kern.rufe("projekte.modell_pfad", self.projekt, self.bereich, self.modell)
        return Path(p) if ok else None

    def version_dir(self, n=None) -> Path | None:
        md = self.modell_dir()
        n = self.version if n is None else n
        if md is None or n is None:
            return None
        return md / "versionen" / f"v{n}"

    def baum(self) -> dict:
        if not self.projekt:
            return {"bereiche": []}
        return kern.wert("projekte.baum", self.projekt, standard={"bereiche": []})

    def modelle_flach(self) -> list[tuple[str, str, str, dict]]:
        """[(bereich_id, bereich_name, modell_id, modell)]"""
        out = []
        for b in self.baum().get("bereiche", []):
            for m in b.get("modelle", []):
                out.append((b["id"], b["name"], m["id"], m))
        return out

    def budgets(self) -> dict:
        if not self.projekt:
            return {}
        return kern.wert("projekte.lade", self.projekt, standard={}).get("budgets", {}) or {}

    def projekt_name(self) -> str:
        if not self.projekt:
            return ""
        pr = kern.wert("projekte.lade", self.projekt, standard={}).get("projekt", {})
        return pr.get("name", self.projekt)
