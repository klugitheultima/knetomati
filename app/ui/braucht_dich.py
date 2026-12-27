"""LE1: „👉 Braucht dich (n)“ – nur das, wo Timo wirklich etwas tun muss.

Gebraucht wird Timo bei
* Aufträgen im Eingang, die er prüfen bzw. freigeben soll (nicht, solange eine KI-Sitzung schon daran arbeitet), und bei
  Aufträgen „Wartet auf dich“ (Ergebnis wartet auf sein Urteil),
* offenen Rückfragen der KI im Chat (``frage``, von Timo noch nicht beantwortet, ``chat.offen()["fragen_an_timo"]``),
* einem Plan, der auf „✓ passt, los“ wartet (RS1, ``runden.plan_status``: wartet / rueckfrage).

Alles andere (bei der KI, wird geknetet, freigegeben) ist „unterwegs“: reine Info, ohne Knopf.
Der Knopf führt zur Auftragstafel mit Filter „Nur was mich braucht“ bzw. in den Chat zur Nachricht; bei mehreren
Zielen klappt ein kleines Menü auf.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QTimer, Qt, Signal
from PySide6.QtWidgets import QMenu, QPushButton

from app import kern
from app.ui.bausteine import _tip_als_karte
from app.ui.deko import GlowKnopf

TAKT_MS = 5000                      # sichtbar: so oft nachsehen (Rückfragen/Pläne kommen ohne „Daten geändert“)
PLAN_WARTET = ("wartet", "rueckfrage")


def _kurz(text: str, n: int = 60) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def auftrag_braucht_dich(a: dict, jetzt=None) -> bool:
    """Muss Timo bei diesem Auftrag etwas tun? Eingang (ohne laufende KI-Bearbeitung) oder „Wartet auf dich“.
    PK1: Geparktes nie (Timo hat es zur Seite gelegt)."""
    if a.get("geparkt"):
        return False
    st = a.get("status")
    if st == "abnahme":
        return True
    if st == "eingang":
        return not kern.wert("auftraege.bearbeitung_gilt", a.get("bearbeitung"), jetzt, standard=False)
    return False


def _unterwegs_art(a: dict, jetzt=None) -> str:
    """„ki“, „kneten“, „freigegeben“, „vorab“, „geparkt“ oder „“ (nicht unterwegs bzw. braucht Timo)."""
    st, weg = a.get("status"), a.get("weg") or "ki"
    if a.get("geparkt") and st in ("eingang", "freigegeben", "in_arbeit", "zurueck", "abnahme", "vorab"):
        return "geparkt"                  # PK1: zur Seite gelegt – weder Timo noch KI
    ki = kern.wert("auftraege.bearbeitung_gilt", a.get("bearbeitung"), jetzt, standard=False)
    if st == "zurueck" or (st in ("eingang", "freigegeben") and ki) or (st == "in_arbeit" and (weg == "skript" or ki)):
        return "ki"
    if st == "vorab":                     # VL1: vorab geliefert – mit Wünschen bei der KI, sonst ruht die Arbeit
        return "ki" if (a.get("vorab_wuensche") or ki) else "vorab"
    if st == "in_arbeit":
        return "kneten"
    if st == "freigegeben":
        return "freigegeben"
    return ""


def unterwegs_zeile(z: dict) -> str:
    """„Unterwegs: 3 bei der KI · 2 werden geknetet · 1 freigegeben“ – nur, was vorkommt; sonst „“."""
    teile = []
    if z.get("ki"):
        teile.append(f"{z['ki']} bei der KI")
    if z.get("kneten"):
        teile.append(f"{z['kneten']} " + ("wird" if z["kneten"] == 1 else "werden") + " geknetet")
    if z.get("freigegeben"):
        teile.append(f"{z['freigegeben']} freigegeben")
    if z.get("vorab"):
        teile.append(f"{z['vorab']} vorab geliefert")
    if z.get("geparkt"):
        teile.append(f"🅿️ {z['geparkt']} geparkt")
    return ("Unterwegs: " + " · ".join(teile)) if teile else ""


def stand(projekt: str | None) -> dict:
    """{"auftraege": [Aufträge, die Timo brauchen], "fragen": [offene KI-Rückfragen], "plan": plan_status | None,
    "unterwegs": {ki, kneten, freigegeben[, vorab]}, "ziele": [...], "n": Anzahl}. Nur lesen."""
    out = {"auftraege": [], "fragen": [], "plan": None, "unterwegs": {"ki": 0, "kneten": 0, "freigegeben": 0},
           "ziele": [], "n": 0}
    if not projekt:
        return out
    for a in kern.wert("auftraege.liste", projekt, standard=[]) or []:
        if auftrag_braucht_dich(a):
            out["auftraege"].append(a)
        else:
            art = _unterwegs_art(a)
            if art:
                out["unterwegs"][art] = out["unterwegs"].get(art, 0) + 1      # „vorab“ (VL1) nur, wenn es vorkommt
    ps = kern.wert("runden.plan_status", projekt, standard={}) or {}
    if ps.get("status") in PLAN_WARTET and ps.get("plan"):
        out["plan"] = ps
    fragen = (kern.wert("chat.offen", projekt, standard={}) or {}).get("fragen_an_timo", []) or []
    out["fragen"] = [m for m in fragen if not (out["plan"] and m.get("id") == out["plan"]["plan"])]
    ziele = []
    if out["auftraege"]:
        n = len(out["auftraege"])
        ziele.append({"art": "auftraege", "n": n,
                      "text": f"📋 {n} Auftrag prüfen / freigeben" if n == 1 else f"📋 {n} Aufträge prüfen / freigeben"})
    if out["plan"]:
        p = out["plan"]
        wofuer = "wartet auf deine Antwort" if p.get("status") == "rueckfrage" else "wartet auf „✓ passt, los“"
        ziele.append({"art": "plan", "mid": p["plan"], "n": 1, "text": f"📋 Plan zur Runde {p.get('runde')} {wofuer}"})
    for m in out["fragen"]:
        ziele.append({"art": "frage", "mid": m.get("id"), "n": 1, "text": f"❓ Rückfrage: {_kurz(m.get('text'))}"})
    out["ziele"] = ziele
    out["n"] = sum(z["n"] for z in ziele)
    return out


def gehe(fenster, kontext, projekt: str | None, ziel: dict) -> None:
    """Zum Ziel springen: Auftragstafel mit Filter „Nur was mich braucht“ oder Chat an die Nachricht."""
    seiten = getattr(fenster, "seiten", {}) or {}
    zeige = getattr(fenster, "zeige", None) or kontext.gehe_zu.emit
    if ziel.get("art") == "auftraege":
        zeige("auftraege")
        tafel = seiten.get("auftraege")
        if tafel is not None and hasattr(tafel, "setze_nur_ich"):
            tafel.setze_nur_ich(True)
        return
    zeige("chat")
    seite = seiten.get("chat")
    if seite is not None and hasattr(seite, "zeige_nachricht") and ziel.get("mid"):
        seite.zeige_nachricht(projekt, ziel["mid"])


class BrauchtDichKnopf(QPushButton):
    """„👉 Braucht dich (n)“ – unsichtbar, solange nichts Timo braucht. Ein Ziel: direkt hin; mehrere: kleines Menü."""

    geaendert = Signal(dict)                             # neuer Stand (auch „unterwegs“) nach jedem Nachsehen

    def __init__(self, fenster, kontext, takt: bool = True):
        super().__init__("👉 Braucht dich")
        self.setObjectName("knopf_primaer")              # wie bausteine.knopf(…, "primaer")
        self.setProperty("rolle", "primaer")
        self.setCursor(Qt.PointingHandCursor)
        GlowKnopf(self)
        _tip_als_karte(self, ("Braucht dich", "Hier musst du etwas tun: Aufträge im Eingang prüfen und freigeben, "
                                              "Rückfragen der KI beantworten oder den Plan zur Runde bestätigen. "
                                              "Alles andere läuft von selbst."))
        self.fenster, self.kontext = fenster, kontext
        self.projekt: str | None = None
        self.st: dict = stand(None)
        self.menue: QMenu | None = None
        self.clicked.connect(self._klick)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setInterval(TAKT_MS)
        self._timer.timeout.connect(self._tick)
        self._takt = takt

    def aktualisieren(self, projekt: str | None, st: dict | None = None) -> dict:
        self.projekt = projekt
        self.st = st if st is not None else stand(projekt)
        n = self.st["n"]
        self.setText(f"👉 Braucht dich ({n})")
        self.setVisible(bool(n))
        if self._takt and not self._timer.isActive():
            self._timer.start()
        self.geaendert.emit(self.st)
        return self.st

    def _tick(self):
        """Nur nachsehen, solange die Umgebung zu sehen ist (der Knopf selbst ist bei n = 0 versteckt)."""
        p = self.parentWidget()
        if p is not None and p.isVisible():
            self.aktualisieren(self.projekt)

    def _klick(self):
        self.aktualisieren(self.projekt)
        ziele = self.st["ziele"]
        if len(ziele) == 1:
            gehe(self.fenster, self.kontext, self.projekt, ziele[0])
        elif ziele:
            self.menue = self.menue_bauen()
            self.menue.popup(self.mapToGlobal(QPoint(0, self.height())))

    def menue_bauen(self) -> QMenu:
        m = QMenu(self)
        m.setObjectName("braucht_dich_menue")
        for z in self.st["ziele"]:
            m.addAction(z["text"], lambda z=z: gehe(self.fenster, self.kontext, self.projekt, z))
        return m
