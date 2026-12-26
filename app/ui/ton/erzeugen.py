"""Geräusch erzeugen (AU3) in der Ton-Welt: Dialog (deutsche Beschreibung → englischer Prompt, Dauer, Varianten, Seed)
und das Einreihen in die Warteschlange der App (Job-Art ``ton``) – dieselbe ComfyUI-Steuerung wie beim Kneten."""
from __future__ import annotations

from PySide6.QtWidgets import QDoubleSpinBox, QLineEdit, QSpinBox

from app import protokoll
from app.ui.bausteine import label, mit_mikro, textfeld
from app.ui.ton.dialoge import _Basis


def _g():
    from core.dienste import geraeusche
    return geraeusche


class GeraeuschDialog(_Basis):
    """Was soll erzeugt werden? Die Beschreibung ist deutsch, das Modell versteht Englisch: Der englische Prompt wird
    aus der Beschreibung vorgeschlagen (einfache Wortliste) und kann frei geändert werden."""

    def __init__(self, eltern, titel: str = "Geräusch erzeugen", beschreibung: str = "", prompt: str = "",
                 name: str | None = "", dauer_s: float | None = None, varianten: int | None = None,
                 seed: int | None = None, varianten_fest: bool = False, hinweis: str = ""):
        super().__init__(eltern, titel)
        self.setMinimumWidth(640)
        g = _g()
        self._prompt_von_hand = bool(prompt)
        self.name = QLineEdit(name or "")
        self.name.setPlaceholderText("z. B. „Stahltür öffnen“")
        self.text = textfeld(beschreibung, hoehe=80, platzhalter="Wie soll es klingen? z. B. „rostige Stahltür, öffnet "
                                                                    "langsam, Knarzen, kurzer Hall“ (oder einsprechen)")
        self.prompt = QLineEdit(prompt)
        self.prompt.setPlaceholderText("englischer Prompt fürs Modell")
        self.prompt.setToolTip("Stable Audio versteht nur Englisch. Der Vorschlag kommt aus einer kleinen Wortliste – "
                               "ändere ihn ruhig. Die KI im Chat kann einen besseren Prompt schreiben.")
        self.prompt.textEdited.connect(lambda _t: setattr(self, "_prompt_von_hand", True))
        self.text.textChanged.connect(self._vorschlag)
        self.dauer = QDoubleSpinBox()
        self.dauer.setRange(g.DAUER_MIN, g.DAUER_MAX)
        self.dauer.setSingleStep(0.5)
        self.dauer.setDecimals(1)
        self.dauer.setSuffix(" s")
        self.dauer.setValue(float(dauer_s or g.STANDARD["dauer_s"]))
        self.varianten = QSpinBox()
        self.varianten.setRange(1, g.VARIANTEN_MAX)
        self.varianten.setValue(int(varianten or g.STANDARD["varianten"]))
        self.varianten.setToolTip("Oft gehörte Geräusche (Schritte, Schüsse) brauchen 3–5 Varianten, damit es im Spiel "
                                  "nicht immer gleich klingt. Jede Variante wird eine eigene Version mit Nummer {nr}.")
        self.varianten.setEnabled(not varianten_fest)
        self.seed = QSpinBox()
        self.seed.setRange(0, 2 ** 31 - 1)
        self.seed.setSpecialValueText("zufällig")
        self.seed.setValue(int(seed or 0))
        self.seed.setToolTip("Gleicher Seed + gleicher Prompt = gleiches Ergebnis. 0 = zufällig. Varianten bekommen Seed, "
                             "Seed+1, Seed+2 …")
        if name is not None:
            self.form.addRow("Name", self.name)
        self.form.addRow("Beschreibung", mit_mikro(self.text))
        self.form.addRow("Prompt (englisch)", self.prompt)
        self.form.addRow("Dauer", self.dauer)
        self.form.addRow("Varianten", self.varianten)
        self.form.addRow("Seed", self.seed)
        st = g.status()
        self.lay.addWidget(label(hinweis or "Stable Audio 3 Small SFX rechnet auf der Grafikkarte (wenige Sekunden je "
                                 "Variante, beim ersten Mal etwas länger). Es läuft in der Warteschlange wie das Kneten. "
                                 "Gemessen wird nach den Vorgaben des Spiels – angeglichen wird nichts automatisch.",
                                 "klein", wort=True))
        self.lay.addWidget(label("Lizenz: Stability AI Community License (für kommerzielle Nutzung bei Stability AI "
                                 "registrieren), Text-Encoder unter den Gemma-Bedingungen – steht im Manifest.",
                                 "klein", wort=True))
        if not st["ok"]:
            self.melde(st["text"])
        if not prompt:
            self._vorschlag()
        self._knoepfe("🎲 Erzeugen")

    def _vorschlag(self):
        if not self._prompt_von_hand:
            self.prompt.setText(_g().prompt_vorschlag(self.text.toPlainText()))

    def _pruefen(self):
        if not _g().status()["ok"]:
            self.melde(_g().status()["text"])
            return
        if not self.prompt.text().strip():
            self.melde("Beschreib das Geräusch – der englische Prompt darf nicht leer sein.")
            return
        self.accept()

    def daten(self) -> dict:
        return {"name": self.name.text().strip(), "beschreibung": self.text.toPlainText().strip(),
                "prompt": self.prompt.text().strip(), "dauer_s": round(self.dauer.value(), 2),
                "varianten": self.varianten.value(), "seed": self.seed.value() or None}


def einreihen(fenster, kontext, tid: str, prompt: str, name: str = "", **kw) -> str | None:
    """Job „Geräusch erzeugen“ in die Warteschlange der App. Rückgabe Job-ID (None, wenn es keine Warteschlange gibt)."""
    ws = getattr(kontext, "warteschlange", None)
    if ws is None:
        fenster.melde("Der KI-Motor ist nicht verfügbar (Warteschlange fehlt).", "fehler")
        return None
    daten = _g().job_daten(kontext.projekt, tid, prompt, name=name, **kw)
    try:
        jid = ws.einreihen("ton", daten)
    except Exception as e:  # noqa: BLE001
        fenster.melde(f"Einreihen ging nicht: {e}", "fehler")
        return None
    protokoll.log(f"Geräusch erzeugen eingereiht: {kontext.projekt}/{tid} ({jid})")
    fenster.melde("🎲 Geräusch wird erzeugt – der Fortschritt steht unten in der Leiste.", "info")
    return jid


def neu_erzeugen(fenster, kontext, dd: dict, tid: str | None = None, auftrag: str | None = None, **felder) -> str | None:
    """Ton-Objekt vorbereiten (neu oder vorhanden) und das Erzeugen einreihen. Rückgabe Ton-ID."""
    try:
        t = _g().vorbereiten(kontext.projekt, dd.get("beschreibung", ""), dd.get("prompt"), tid, dd.get("name", ""),
                             **felder)
    except Exception as e:  # noqa: BLE001
        fenster.melde(f"Ging nicht: {e}", "warn")
        return None
    einreihen(fenster, kontext, t["id"], dd["prompt"], t.get("name", ""), dauer_s=dd.get("dauer_s"),
              varianten=dd.get("varianten"), seed=dd.get("seed"), beschreibung=dd.get("beschreibung", ""),
              auftrag=auftrag)
    kontext.aktualisieren()
    return t["id"]
