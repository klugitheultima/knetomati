"""Sauber beenden: Fenster zu = Programm zu, ohne Reste.

* ``aktive_jobs(ws)`` – was in der Warteschlange noch wartet oder läuft.
* ``frage_beim_schliessen`` – „Abbrechen & beenden“ / „Fertig machen, dann beenden“ / „Zurück“.
  Ist der Nachtbetrieb an, steht das deutlich im Dialog („der Rechner geht aus, wenn alles fertig ist“), und
  „Fertig machen“ heißt dann: Fenster weg, im Hintergrund weiterarbeiten und warten (auch auf Wach-Sperren),
  danach Countdown und Ausschalten (siehe ``app/nachtbetrieb.py``).
* ``abbrechen_und_warten(ws, …)`` – Jobs abbrechen, kurz warten, hängende Blender-Läufe beenden,
  Aufträge nicht auf „In Arbeit“ hängen lassen.
* ``kinder_beenden()`` – Blender-Prozesse, die dieses Programm gestartet hat (eigene Prozessgruppe), beenden.
  ComfyUI beendet die Warteschlange selbst – und nur, wenn Knet-O-MatI es gestartet hat.
"""

from __future__ import annotations

import os
import signal
import time
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout

AKTIV = ("wartend", "laeuft", "wartet_gpu")
ZURUECK, ABBRECHEN, FERTIG = "zurueck", "abbrechen", "fertig"


def aktive_jobs(ws) -> list[dict]:
    if ws is None or not hasattr(ws, "liste"):
        return []
    try:
        return [j for j in ws.liste() if j.get("status") in AKTIV]
    except Exception:  # noqa: BLE001
        return []


def niemand_sieht_zu() -> bool:
    """Ohne Bildschirm (offscreen, Tests) kann niemand eine Frage beantworten."""
    return QGuiApplication.platformName() in ("offscreen", "minimal")


def _jobtext(jobs: list[dict]) -> str:
    laeuft = [j for j in jobs if j.get("status") != "wartend"]
    wartet = len(jobs) - len(laeuft)
    teile = []
    if laeuft:
        j = laeuft[0]
        teile.append(f"Gerade läuft: <b>{(j.get('daten') or {}).get('modell') or j.get('art', 'Auftrag')}</b>"
                     f" ({int(round(100 * float(j.get('anteil') or 0)))} %)")
    if wartet:
        teile.append(f"{wartet} {'Auftrag wartet' if wartet == 1 else 'Aufträge warten'} noch")
    return "<br>".join(teile)


NACHT_HINWEIS = "🌙 Nachtbetrieb ist an – der Rechner geht aus, wenn alles fertig ist."


def frage_beim_schliessen(fenster, jobs: list[dict], nacht: str | None = None) -> str:
    """Zeigt die Wahl und gibt ZURUECK, ABBRECHEN oder FERTIG zurück (ohne Bildschirm: ABBRECHEN).

    ``nacht`` = worauf der Nachtbetrieb noch wartet (z. B. „wartet auf: 2 Wach-Sperren (AN1, CM2)“) oder None,
    wenn er aus ist. Mit Nachtbetrieb kommt die Frage auch ohne laufende Jobs."""
    if niemand_sieht_zu():
        return ABBRECHEN
    from app.ui.bausteine import knopf, label
    from app.ui.dialoge import _Dialog
    from app.ui import hovercard
    titel = "Knet-O-MatI ist noch beschäftigt" if jobs else "Nachtbetrieb ist an"
    dlg = _Dialog(fenster, titel, 560)
    if nacht is not None:
        n = label(NACHT_HINWEIS, "fett", wort=True)
        n.setStyleSheet("font-size: 16px; padding: 4px 0 6px 0;")
        dlg.l.addWidget(n)
        if nacht:
            dlg.l.addWidget(label(f"Nachtbetrieb {nacht}.", "dim", wort=True))
    if jobs:
        t = label(_jobtext(jobs), "text", wort=True)
        t.setTextFormat(Qt.RichText)
        dlg.l.addWidget(t)
    dlg.l.addWidget(label("Was soll passieren?", "dim"))
    dlg.l.addSpacing(8)
    wahl = [ZURUECK]
    h = QHBoxLayout()

    def setze(w):
        wahl[0] = w
        dlg.accept()
    b_zur = knopf("Zurück", "leise", lambda: setze(ZURUECK))
    if jobs:
        ab_text = "Abbrechen & beenden"
        ab_hilfe = ("Hört sofort auf. Halb fertige Aufträge kommen zurück in den Eingang "
                    "(oder nach „Wartet auf dich“, wenn schon eine Version da ist).")
    else:
        ab_text, ab_hilfe = "Jetzt beenden", "Das Programm geht sofort zu."
    if nacht is not None:
        ab_text += " (Rechner bleibt an)"
        ab_hilfe += " Der Nachtbetrieb wird ausgeschaltet, der Rechner bleibt an."
        fertig_text = "Fertig machen, dann Rechner aus" if jobs else "Im Hintergrund warten, dann Rechner aus"
        fertig_hilfe = ("Das Fenster geht zu, die Arbeit läuft im Hintergrund weiter (Symbol im Systembereich). "
                        "Wenn alle Aufträge fertig sind und keine KI-Sitzung mehr arbeitet (Wach-Sperren), "
                        "kommt ein Countdown von 2 Minuten mit „Nicht ausschalten“, dann geht der Rechner aus. "
                        "Ein neuer Start von Knet-O-MatI holt das Fenster zurück.")
    else:
        fertig_text = "Fertig machen, dann beenden"
        fertig_hilfe = ("Das Fenster geht zu, die Arbeit läuft weiter. "
                        "Nach dem letzten Auftrag beendet sich das Programm selbst.")
    b_ab = knopf(ab_text, "gefahr", lambda: setze(ABBRECHEN))
    hovercard.karte(b_ab, ab_text, ab_hilfe)
    b_fertig = knopf(fertig_text, "primaer", lambda: setze(FERTIG))
    hovercard.karte(b_fertig, fertig_text, fertig_hilfe)
    b_zur.setDefault(True)
    h.addWidget(b_zur)
    h.addStretch(1)
    h.addWidget(b_ab)
    h.addWidget(b_fertig)
    dlg.l.addLayout(h)
    dlg.exec()
    return wahl[0]


# ---------------------------------------------------------------------------------------------- Kindprozesse
def _kinder(pid: int | None = None) -> list[tuple[int, str]]:
    """(PID, Befehlszeile) aller direkten Kindprozesse (Linux /proc)."""
    pid = os.getpid() if pid is None else pid
    aus = []
    for p in Path("/proc").iterdir() if Path("/proc").is_dir() else []:
        if not p.name.isdigit():
            continue
        try:
            stat = (p / "stat").read_text()
            ppid = int(stat.rsplit(")", 1)[1].split()[1])
            if ppid != pid:
                continue
            cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
        except (OSError, ValueError, IndexError):
            continue
        aus.append((int(p.name), cmd))
    return aus


def blender_kinder() -> list[int]:
    return [pid for pid, cmd in _kinder() if "blender" in Path(cmd.split(" ", 1)[0] or "x").name.lower()
            or (" -b " in f" {cmd} " and "--python" in cmd)]


def kinder_beenden(warten_s: float = 3.0) -> int:
    """Beendet Blender-Läufe dieses Programms samt ihrer Prozessgruppe. Gibt die Anzahl zurück."""
    pids = blender_kinder()
    for pid in pids:
        for sig in (signal.SIGTERM,):
            try:
                os.killpg(os.getpgid(pid), sig)
            except (ProcessLookupError, PermissionError):
                try:
                    os.kill(pid, sig)
                except (ProcessLookupError, PermissionError):
                    pass
    ende = time.time() + warten_s
    while pids and time.time() < ende and any(Path(f"/proc/{p}").exists() for p in pids):
        time.sleep(0.1)
        for p in pids:                                     # Zombies einsammeln
            try:
                os.waitpid(p, os.WNOHANG)
            except ChildProcessError:
                pass
    for pid in pids:
        if Path(f"/proc/{pid}").exists():
            try:
                os.killpg(os.getpgid(pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
    return len(pids)


# ---------------------------------------------------------------------------------------------- Abbrechen
def _warte(bedingung, sek: float):
    ende = time.time() + sek
    while time.time() < ende:
        if bedingung():
            return True
        loop = QEventLoop()
        QTimer.singleShot(60, loop.quit)
        loop.exec()
    return bedingung()


def _auftrag_zuruecksetzen(job: dict):
    """Wie warteschlange._nach_abbruch, falls ein Blender-Lauf hart beendet werden musste (dann endet der Job als „Fehler“)."""
    from app import kern
    d = job.get("daten") or {}
    if not (d.get("projekt") and d.get("auftrag")):
        return
    a = kern.wert("auftraege.lade", d["projekt"], d["auftrag"], standard={})
    if a.get("status") not in ("in_arbeit", "zurueck"):
        return
    hat = False
    ok, md = kern.rufe("projekte.modell_pfad", d["projekt"], d.get("bereich", ""), d.get("modell", ""))
    if ok:
        hat = any((Path(md) / "versionen").glob("v*/manifest.json"))
    kern.rufe("auftraege.status_setzen", d["projekt"], d["auftrag"], "abnahme" if hat else "eingang",
              "Abgebrochen, weil das Programm beendet wurde")


def abbrechen_und_warten(ws, warten_s: float = 8.0) -> list[dict]:
    """Bricht alle aktiven Jobs ab und wartet kurz, bis der laufende wirklich steht.
    Hängt ein Blender-Lauf, wird er beendet. Gibt die betroffenen Jobs zurück."""
    jobs = aktive_jobs(ws)
    if not jobs or not hasattr(ws, "abbrechen"):
        return jobs
    for j in jobs:
        try:
            ws.abbrechen(j["id"])
        except Exception:  # noqa: BLE001
            pass
    ids = {j["id"] for j in jobs}
    still = lambda: not any(j["id"] in ids for j in aktive_jobs(ws))
    if not _warte(still, warten_s):
        if kinder_beenden():
            _warte(still, 5.0)
    for j in (x for x in (ws.liste() if hasattr(ws, "liste") else []) if x["id"] in ids):
        if j.get("status") == "fehler":                    # durch das harte Beenden gescheitert
            _auftrag_zuruecksetzen(j)
    return jobs
