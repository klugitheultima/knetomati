"""„📝 Was ist neu in vN“ (AE1): Änderungsbericht einer Version in Klartext – Wunsch für Wunsch.

Gemeinsam für die 3D-Ansicht (eigene Schublade „Was ist neu“) und „Entscheiden“ (Knopf unter dem Bild, öffnet ein
Fenster). Oben stehen der Kurztext und Timos Wünsche zur Vorversion mit ✓ / ◐ / ✗ / ? und der Erklärung, darunter
„Außerdem geändert“ und „Noch offen“. Ein Klick auf einen Wunsch springt in der 3D-Ansicht zur Markierung (Kamera,
Zustand, Stellung) der Vorversion. Die bisherige ``bericht.md`` (Technik) steht eingeklappt unter „🔧 Technische Details“.
Alte Versionen ohne Bericht: „Kein Änderungsbericht“ und die bisherige Verlaufsnotiz.

Daten: ``bericht_daten`` (ohne Qt, testbar) aus ``core.dienste.aenderungen``.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app import kern
from app.theme import FARBEN, GROESSE
from app.ui.bausteine import knopf, label

STATUS_ANZEIGE = {      # Schlüssel → (Zeichen, Wort, Farbe)
    "umgesetzt": ("✓", "umgesetzt", "ok"),
    "teilweise": ("◐", "teilweise", "warn"),
    "nicht_umgesetzt": ("✗", "nicht umgesetzt", "bad"),
    "rueckfrage": ("?", "Rückfrage", "cyan"),
    None: ("·", "keine Angabe", "dim"),
}
TECHNIK_MAX = 6000          # bericht.md: so viele Zeichen höchstens anzeigen


def knopf_text(n: int | None) -> str:
    return f"📝 Was ist neu in v{n}" if n is not None else "📝 Was ist neu"


def _verlaufsnotiz(projekt: str | None, modell: str, n: int, q: int | None) -> str:
    """Bisherige Notiz zur Version aus dem Chat (Statuszeile „liegt zur Abnahme“ bzw. KI-Nachricht zu vN)."""
    try:
        from app.ui import entscheidung
        msgs, _ = entscheidung._antworten(projekt, modell)
        return entscheidung._verlaufsnotiz(msgs, q if q is not None else n - 1, [n])
    except Exception:  # noqa: BLE001 – nur Beiwerk
        return ""


def bericht_daten(vd: Path | None, projekt: str | None = None) -> dict | None:
    """Alles für die Anzeige: {version, quell_version, bericht (dict|None), kurz, wuensche: [{wunsch_id, markierung,
    version, text, status, umsetzung, bild (Path|None), vorbilder [Path], kamera, punkt, pose, zustand, allgemein}],
    sonstiges, offen, verlauf (nur ohne Bericht), technik (Text der bericht.md)}. None ohne Version."""
    if vd is None or not Path(vd).is_dir():
        return None
    vd = Path(vd)
    n = int(vd.name[1:]) if vd.name[1:].isdigit() else None
    bericht = kern.wert("aenderungen.lesen", vd, standard=None)
    q = (bericht or {}).get("quell_version") if bericht else kern.wert("aenderungen.quell_version", vd, standard=None)
    if bericht:
        wuensche = [dict(w) for w in bericht.get("wuensche") or []]
    else:
        wuensche = [dict(w, status=None, umsetzung="") for w in
                    (kern.wert("aenderungen.wuensche_vorbelegen", vd, q, standard=[]) or [])]
    qd = vd.parent / f"v{q}" if q is not None else None
    marken = {m.get("nr"): m for m in (kern.wert("versionen.markierungen_lesen", qd, standard=[]) or [])} if qd else {}
    for w in wuensche:
        m = marken.get(w.get("markierung")) if w.get("markierung") is not None else None
        wd = vd.parent / f"v{w.get('version')}" if w.get("version") is not None else qd
        w["bild"] = (vd / w["bild"]) if w.get("bild") and (vd / w["bild"]).is_file() else None
        w["vorbilder"] = []
        if m:
            for k in ("kamera", "punkt", "pose", "zustand"):
                w[k] = m.get(k)
            if m.get("allgemein") or not m.get("punkt"):
                w["allgemein"] = True
            w["vorbilder"] = [wd / p for p in (m.get("vorbilder") or []) if wd is not None and (wd / p).is_file()]
            stelle = [wd / m["bild"]] if m.get("bild") and wd is not None else []
            w["stelle_bild"] = next((p for p in stelle + ([wd / "wunschbilder" / f"m{m['nr']}.png"] if wd else [])
                                     if p.is_file()), None)
    technik = ""
    if (vd / "bericht.md").is_file():
        try:
            technik = (vd / "bericht.md").read_text(encoding="utf-8")[:TECHNIK_MAX]
        except OSError:
            technik = ""
    modell = vd.parent.parent.name
    return {"version": n, "quell_version": q, "bericht": bericht, "kurz": (bericht or {}).get("kurz", ""),
            "wuensche": wuensche, "sonstiges": list((bericht or {}).get("sonstiges") or []),
            "offen": list((bericht or {}).get("offen") or []),
            "verlauf": "" if bericht else _verlaufsnotiz(projekt, modell, n or 0, q), "technik": technik.strip()}


def zahlen_text(wuensche: list[dict]) -> str:
    """„✓ 2 umgesetzt · ◐ 1 teilweise“."""
    z: dict = {}
    for w in wuensche:
        z[w.get("status")] = z.get(w.get("status"), 0) + 1
    teile = []
    for s in ("umgesetzt", "teilweise", "nicht_umgesetzt", "rueckfrage", None):
        if z.get(s):
            sym, wort, _ = STATUS_ANZEIGE[s]
            teile.append(f"{sym} {z[s]} {wort}")
    return " · ".join(teile)


class WunschZeile(QFrame):
    """Ein Wunsch der Vorversion mit Status und Erklärung. Klick springt zur Markierung der Vorversion."""

    gewaehlt = Signal(dict)

    def __init__(self, w: dict, gross: bool = True):
        super().__init__()
        self.w = w
        self.setObjectName("ae_wunsch")
        sym, wort, farbe = STATUS_ANZEIGE.get(w.get("status"), STATUS_ANZEIGE[None])
        f = FARBEN.get(farbe, FARBEN["dim"])
        self.setStyleSheet(f"QFrame#ae_wunsch {{ border: 1px solid {FARBEN['line']}; border-left: 4px solid {f}; "
                           f"border-radius: 8px; background: rgba(255,255,255,6); }} "
                           f"QFrame#ae_wunsch:hover {{ border-color: {FARBEN['cyan']}; border-left: 4px solid {f}; }}")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(5)
        kopf = QHBoxLayout()
        kopf.setSpacing(8)
        self.l_status = label(f"{sym} {wort}", None)
        self.l_status.setObjectName("ae_status")
        self.l_status.setStyleSheet(f"color: {FARBEN['auf_akzent'] if farbe != 'dim' else FARBEN['text']}; background: {f}; "
                                    f"border-radius: 9px; padding: 1px 8px; font-weight: 700; font-size: {GROESSE['klein']}px;")
        kopf.addWidget(self.l_status, 0, Qt.AlignVCenter)
        nr = (f"Nr. {w['markierung']}" if w.get("markierung") is not None else
              ("Anmerkung" if w.get("wunsch_id") == "anmerkung" else "Wunsch im Chat"))
        nummer = (f"v{w['version']} · " if w.get("version") is not None else "") + nr
        if w.get("allgemein") and w.get("markierung") is not None:
            nummer += " · ohne Stelle"
        self.l_nummer = label(nummer, "klein")
        self.l_nummer.setStyleSheet(f"color: {FARBEN['dim']}; font-weight: 700;")
        kopf.addWidget(self.l_nummer, 0, Qt.AlignVCenter)
        kopf.addStretch(1)
        v.addLayout(kopf)
        self.l_wunsch = label(f"Dein Wunsch: „{w.get('text', '')}“", "dim", wort=True)
        self.l_wunsch.setObjectName("ae_wunsch_text")
        self.l_wunsch.setTextFormat(Qt.PlainText)
        self.l_wunsch.setStyleSheet(f"font-style: italic; font-size: {GROESSE['basis']}px;")
        v.addWidget(self.l_wunsch)
        um = (w.get("umsetzung") or "").strip()
        self.l_umsetzung = label(um or ("Dazu steht noch nichts im Bericht." if w.get("status") is None else ""), "text", wort=True)
        self.l_umsetzung.setObjectName("ae_umsetzung")
        self.l_umsetzung.setTextFormat(Qt.PlainText)
        self.l_umsetzung.setStyleSheet(f"font-size: {GROESSE['text'] if gross else GROESSE['basis']}px;"
                                       + ("" if um else f" color: {FARBEN['dim']};"))
        self.l_umsetzung.setVisible(bool(self.l_umsetzung.text()))
        v.addWidget(self.l_umsetzung)
        for l_ in (self.l_status, self.l_nummer, self.l_wunsch, self.l_umsetzung):
            l_.setAttribute(Qt.WA_TransparentForMouseEvents)
        bilder = []
        from app.ui.pruefliste import _Vorschau
        if w.get("stelle_bild"):
            bilder.append((_Vorschau(Path(w["stelle_bild"]), True, 96, 72, f"{nummer}: Stelle beim Markieren"), "Stelle"))
        if w.get("bild"):
            bilder.append((_Vorschau(Path(w["bild"]), False, 96, 72, f"{nummer}: Vorher/Nachher"), "Vorher/Nachher"))
        for p in w.get("vorbilder") or []:
            bilder.append((_Vorschau(Path(p), False, 72, 72, f"{nummer}: Vorbild von dir"), "Vorbild"))
        if bilder:
            reihe = QHBoxLayout()
            reihe.setSpacing(8)
            for b, etikett in bilder:
                sp = QVBoxLayout()
                sp.setSpacing(2)
                sp.addWidget(b)
                e = label(etikett, "klein")
                e.setObjectName("ae_bild_etikett")
                e.setStyleSheet(f"color: {FARBEN['dim']}; font-size: {GROESSE['mini']}px;")
                sp.addWidget(e, 0, Qt.AlignHCenter)
                reihe.addLayout(sp)
            reihe.addStretch(1)
            v.addLayout(reihe)
        hat_stelle = bool(w.get("kamera") or w.get("punkt") or w.get("pose") or w.get("zustand"))
        self.setToolTip("Klick: in der 3D-Ansicht zur markierten Stelle der Vorversion springen" if hat_stelle
                        else "Wunsch ohne Stelle – Klick zeigt das Modell in der 3D-Ansicht")

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            ev.accept()
            self.gewaehlt.emit(self.w)
            return
        super().mousePressEvent(ev)


class AenderungsBericht(QWidget):
    """Der ganze Bericht als Widget (ohne eigenen Rollbereich – Schublade bzw. Fenster rollen)."""

    gewaehlt = Signal(dict)

    def __init__(self, gross: bool = True):
        super().__init__()
        self.setObjectName("aenderungsbericht")
        self.gross = gross
        self.daten: dict | None = None
        self.zeilen: list[WunschZeile] = []
        self._l = QVBoxLayout(self)
        self._l.setContentsMargins(0, 0, 0, 0)
        self._l.setSpacing(10)

    def _leeren(self):
        while self._l.count():
            it = self._l.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        self.zeilen = []

    def _abschnitt(self, titel: str, punkte: list[str]):
        if not punkte:
            return
        self._l.addWidget(label(titel, "h3"))
        for p in punkte:
            t = label("•  " + p, "text", wort=True)
            t.setTextFormat(Qt.PlainText)
            self._l.addWidget(t)

    def setze(self, daten: dict | None):
        self._leeren()
        self.daten = daten
        if not daten:
            self._l.addWidget(label("Keine Version gewählt.", "dim"))
            return
        n, q = daten.get("version"), daten.get("quell_version")
        titel = label(knopf_text(n), "h2")
        titel.setObjectName("ae_titel")
        self._l.addWidget(titel)
        if q is not None:
            self._l.addWidget(label(f"gegenüber v{q}", "dim"))
        if daten.get("bericht"):
            kurz = label(daten.get("kurz") or "", "text", wort=True)
            kurz.setObjectName("ae_kurz")
            kurz.setTextFormat(Qt.PlainText)
            kurz.setStyleSheet(f"font-size: {GROESSE['text']}px; font-weight: 600;")
            self._l.addWidget(kurz)
        else:
            k = label("Kein Änderungsbericht zu dieser Version.", "warn", wort=True)
            k.setObjectName("ae_kein_bericht")
            self._l.addWidget(k)
            if daten.get("verlauf"):
                box = QFrame()
                box.setObjectName("ae_verlauf_box")
                box.setStyleSheet(f"QFrame#ae_verlauf_box {{ background: rgba(0, 229, 255, 14); border-left: 3px solid "
                                  f"{FARBEN['cyan']}; border-radius: 4px; }}")
                bl = QVBoxLayout(box)
                bl.setContentsMargins(8, 4, 6, 4)
                bl.addWidget(label("Bisherige Notiz der KI:", "klein"))
                t = label(daten["verlauf"], "text", wort=True)
                t.setObjectName("ae_verlauf")
                t.setTextFormat(Qt.PlainText)
                bl.addWidget(t)
                self._l.addWidget(box)
        ws = daten.get("wuensche") or []
        if ws:
            kopf = label(f"Deine Wünsche zu v{q}" if q is not None else "Deine Wünsche", "h3")
            self._l.addWidget(kopf)
            if daten.get("bericht"):
                z = label(zahlen_text(ws), "klein")
                z.setObjectName("ae_zahlen")
                self._l.addWidget(z)
            for w in ws:
                zl = WunschZeile(w, self.gross)
                zl.gewaehlt.connect(self.gewaehlt)
                self.zeilen.append(zl)
                self._l.addWidget(zl)
        elif daten.get("bericht"):
            self._l.addWidget(label(f"Zu v{q} hattest du keine Wünsche notiert." if q is not None else
                                    "Keine Wünsche zur Vorversion.", "dim", wort=True))
        self._abschnitt("Außerdem geändert", daten.get("sonstiges") or [])
        self._abschnitt("Noch offen", daten.get("offen") or [])
        if daten.get("technik"):
            from app.ui.panel_stil import FaltAbschnitt
            f = FaltAbschnitt("🔧", "Technische Details", "Notiz der KI für Fachleute (bericht.md).", offen=False)
            f.setObjectName("ae_technik")
            t = label(daten["technik"], "dim", wort=True)
            t.setObjectName("ae_technik_text")
            t.setTextFormat(Qt.PlainText)
            t.setTextInteractionFlags(Qt.TextSelectableByMouse)
            t.setStyleSheet(f"font-size: {GROESSE['klein']}px;")
            f.add(t)
            self.technik = f
            self._l.addWidget(f)
        else:
            self.technik = None


class BerichtDialog(QDialog):
    """„Entscheiden“: der Bericht in einem eigenen Fenster. Klick auf einen Wunsch schließt es und meldet den Wunsch."""

    gewaehlt = Signal(dict)

    def __init__(self, parent, daten: dict | None):
        super().__init__(parent)
        self.setObjectName("ae_dialog")
        self.setWindowTitle(knopf_text((daten or {}).get("version")))
        self.resize(620, 680)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 12, 12, 12)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        innen = QWidget()
        il = QVBoxLayout(innen)
        il.setContentsMargins(4, 4, 8, 4)
        self.bericht = AenderungsBericht()
        self.bericht.setze(daten)
        self.bericht.gewaehlt.connect(self._gewaehlt)
        il.addWidget(self.bericht)
        il.addStretch(1)
        scroll.setWidget(innen)
        v.addWidget(scroll, 1)
        v.addWidget(knopf("Schließen", klick=self.accept), 0, Qt.AlignRight)

    def _gewaehlt(self, w: dict):
        self.accept()
        self.gewaehlt.emit(w)
