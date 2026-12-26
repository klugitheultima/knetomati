"""Prüfliste (UI13, PL1): Welche Wünsche hast du zu den Vorversionen geschrieben – und sind sie umgesetzt?

Gemeinsam für die 3D-Ansicht und „Entscheiden“ – beide nutzen dasselbe Eintrags-Widget ``PruefEintrag``:

- 3D-Ansicht (PL1): eigene Kachel „✔ Zu prüfen“ rechts direkt unter „Deine Wünsche“ (``PruefKachel``, mit Zähler) und eine
  eigene Schublade „Zu prüfen“ in voller Höhe (``PrueflisteWidget(gross=True)``): kein eigener Rollbereich, die Schublade
  rollt; jeder Eintrag zeigt Kopfzeile, den ganzen Wunschtext, ein großes Bild (Klick vergrößert), die Antwort der KI
  (lang: „mehr“) und Knöpfe „📍 Zur Stelle springen“, „✓ Erledigt“ und „✗ Noch nicht umgesetzt“.
- Entscheiden: kompakt unter dem Bild (klappt per Klick auf „n Anmerkungen offen“ auf), gleiche Einträge in klein.

Daten: ``entscheidung.pruefliste`` (dieselben Markierungen/Anmerkungen wie die „offenen Anmerkungen“, keine Kopie).
Abhaken („Erledigt“) kann nur Timo in der App; die KI meldet höchstens „umgesetzt“.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from app.theme import FARBEN, GROESSE
from app.ui.bausteine import knopf, label
from app.ui.deko import FlowLayout
from app.ui.hovercard import karte

STATUS = {"offen": ("☐", "offen", "warn"), "umgesetzt": ("☐", "laut KI umgesetzt – prüfen", "cyan"),
          "geprueft": ("☑", "von dir geprüft", "ok")}
REIHENFOLGE = {"offen": 0, "umgesetzt": 1, "geprueft": 2}
TEXT_LANG = 220            # kompakt: längere Wunschtexte klappen mit „mehr“ auf (nichts wird stumm abgeschnitten)
ANTWORT_LANG = 240         # Antwort der KI: ab hier „mehr ▾“


def _knapp(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " …"


def kopf_text(zahlen: dict) -> str:
    """„1 offen · 1 laut KI umgesetzt · 2 geprüft“ (nur was vorkommt)."""
    teile = [f"{zahlen['offen']} offen"] if zahlen.get("offen") else []
    if zahlen.get("umgesetzt"):
        teile.append(f"{zahlen['umgesetzt']} laut KI umgesetzt")
    if zahlen.get("geprueft"):
        teile.append(f"{zahlen['geprueft']} geprüft")
    return " · ".join(teile) or "nichts zu prüfen"


def zu_pruefen(zahlen: dict) -> int:
    return int(zahlen.get("offen", 0)) + int(zahlen.get("umgesetzt", 0))


def zaehler_text(zahlen: dict) -> str:
    """„✔ 3 zu prüfen“ bzw. „alles geprüft ✓“ (für Kachel und Schublade)."""
    n = zu_pruefen(zahlen)
    return f"✔ {n} zu prüfen" if n else "alles geprüft ✓"


def gleich(a: dict | None, b: dict | None) -> bool:
    """Derselbe Eintrag (Version + Nummer; Nummer None = freie Anmerkung)?"""
    return bool(a and b) and a.get("version") == b.get("version") and a.get("nr") == b.get("nr") \
        and str(a.get("vd") or "") == str(b.get("vd") or "")


def bild_des_eintrags(e: dict) -> tuple[Path | None, bool]:
    """(Bildpfad, ist_stelle): das Bild der Stelle (beim Markieren aufgenommen) – sonst die erste Vorschau der Version."""
    if e.get("bild") and Path(e["bild"]).is_file():
        return Path(e["bild"]), True
    vd = e.get("vd")
    if vd is not None:
        try:
            from app.ui import entscheidung
            bilder = entscheidung.bilder_der_version(Path(vd))
        except Exception:  # noqa: BLE001 – Vorschau ist nur Beiwerk
            bilder = []
        if bilder:
            return Path(bilder[0]), False
    return None, False


class BildDialog(QDialog):
    """Großansicht eines Vorschaubilds (Klick oder Esc schließt)."""

    def __init__(self, parent, pfad: Path, titel: str):
        super().__init__(parent)
        self.setWindowTitle(titel)
        self.setObjectName("pruef_bild_dialog")
        self.setStyleSheet(f"QDialog#pruef_bild_dialog {{ background: {FARBEN['bild_dunkel']}; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(8)
        t = label(titel, "fett", wort=True)
        v.addWidget(t)
        pm = QPixmap(str(pfad))
        scr = (parent.screen() if parent is not None else None)
        groesse = scr.availableGeometry().size() * 0.8 if scr is not None else QSize(1200, 800)
        self.bild = QLabel()
        self.bild.setObjectName("pruef_bild_gross")
        self.bild.setAlignment(Qt.AlignCenter)
        if not pm.isNull():
            self.bild.setPixmap(pm.scaled(groesse.boundedTo(QSize(max(pm.width(), 900), max(pm.height(), 640))),
                                          Qt.KeepAspectRatio, Qt.SmoothTransformation))
        v.addWidget(self.bild, 1)
        v.addWidget(knopf("Schließen", klick=self.accept), 0, Qt.AlignRight)

    def mousePressEvent(self, ev):
        self.accept()


class _Vorschau(QLabel):
    """Klickbares Vorschaubild; Klick öffnet die Großansicht."""

    def __init__(self, pfad: Path, ist_stelle: bool, breite: int, hoehe: int, titel: str):
        super().__init__()
        self.pfad, self.titel = pfad, titel
        self.setObjectName("pruef_bild")
        pm = QPixmap(str(pfad))
        self.setFixedSize(breite, hoehe)
        self.setAlignment(Qt.AlignCenter)
        if not pm.isNull():
            self.setPixmap(pm.scaled(breite - 4, hoehe - 4, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.setStyleSheet(f"QLabel#pruef_bild {{ border: 1px solid {FARBEN['line']}; border-radius: 8px; "
                           f"background: {FARBEN['bild_dunkel']}; }} QLabel#pruef_bild:hover {{ border-color: {FARBEN['cyan']}; }}")
        self.setCursor(Qt.PointingHandCursor)
        karte(self, "Bild der Stelle" if ist_stelle else "Vorschau der Version",
              ("So sah die Stelle beim Markieren aus." if ist_stelle else
               "Von dieser Stelle gibt es kein eigenes Bild – das ist die Vorschau der Version.") + " Klick vergrößert.")

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            ev.accept()
            self.dialog = BildDialog(self.window(), self.pfad, self.titel)
            self.dialog.open()
            return
        super().mousePressEvent(ev)


class _Falttext(QWidget):
    """Text, der ab ``grenze`` Zeichen gekürzt mit „mehr ▾“ erscheint und sich aufklappen lässt."""

    def __init__(self, text: str, rolle: str, grenze: int, stil: str = "", name: str = ""):
        super().__init__()
        self.voll = " ".join((text or "").split())
        self.grenze = grenze
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        self.text = label("", rolle, wort=True)
        if name:
            self.text.setObjectName(name)
        if stil:
            self.text.setStyleSheet(stil)
        self.text.setTextFormat(Qt.PlainText)
        self.text.setAttribute(Qt.WA_TransparentForMouseEvents)
        v.addWidget(self.text)
        self.b_mehr = None
        if len(self.voll) > grenze:
            self.b_mehr = knopf("mehr ▾", "leise", klick=lambda: self.umschalten())
            self.b_mehr.setObjectName("pruef_mehr")
            self.b_mehr.setStyleSheet(f"padding: 1px 6px; font-size: {GROESSE['klein']}px; color: {FARBEN['cyan']};")
            v.addWidget(self.b_mehr, 0, Qt.AlignLeft)
        self.offen = False
        self._zeigen()

    def umschalten(self):
        self.offen = not self.offen
        self._zeigen()

    def _zeigen(self):
        lang = len(self.voll) > self.grenze
        self.text.setText(self.voll if (self.offen or not lang) else _knapp(self.voll, self.grenze))
        if self.b_mehr is not None:
            self.b_mehr.setText("weniger ▴" if self.offen else "mehr ▾")


class PruefEintrag(QFrame):
    """Ein Wunsch einer Vorversion. ``gross``: Schublade „Zu prüfen“ (großes Bild, ganzer Text, Knöpfe mit Text);
    sonst kompakt (Entscheiden). Ein Klick auf die Fläche springt wie „📍 Zur Stelle springen“."""

    gewaehlt = Signal(dict)
    abhaken = Signal(dict, bool)
    nicht_umgesetzt = Signal(dict)

    def __init__(self, e: dict, kompakt: bool = True, gross: bool = False):
        super().__init__()
        self.e = e
        self.gross = gross
        self.aktiv = False
        self.setObjectName("pruef_eintrag")
        sym, wort, farbe = STATUS.get(e["status"], STATUS["offen"])
        self.rand = {"warn": FARBEN["warn"], "cyan": FARBEN["cyan"], "ok": FARBEN["ok"]}[farbe]
        self._stil()
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10) if gross else v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(8 if gross else 4)

        # --- Kopfzeile: Version · Nr. · Kategorie … Status
        kopf = QHBoxLayout()
        kopf.setSpacing(8)
        from app.ui.aenderung_chips import kurztext
        nummer = f"v{e['version']}" + (f" · Nr. {e['nr']}" if e.get("nr") is not None else " · Anmerkung")
        self.l_nummer = label(nummer, None)
        self.l_nummer.setObjectName("pruef_nummer")
        self.l_nummer.setStyleSheet(f"color: {FARBEN['text']}; font-weight: 800; font-size: "
                                    f"{GROESSE['gross'] if gross else GROESSE['klein']}px;")
        kopf.addWidget(self.l_nummer, 0, Qt.AlignVCenter)
        meta = []
        if e.get("arten"):
            meta.append(kurztext(e["arten"]))
        if (e.get("pose") or {}).get("name"):
            meta.append(f"◐ {e['pose']['name']}")
        elif e.get("zustand"):
            meta.append(f"🧪 {e['zustand']}")
        if e.get("allgemein") and e.get("nr") is not None:
            meta.append("ohne Stelle")
        self.l_meta = label(" · ".join(meta), "klein", wort=True)
        self.l_meta.setObjectName("pruef_meta")
        self.l_meta.setStyleSheet(f"color: {FARBEN['dim']}; font-size: {GROESSE['klein'] if gross else GROESSE['mini']}px;")
        self.l_status = label(wort, None)
        self.l_status.setObjectName("pruef_status")
        self.l_status.setStyleSheet(f"color: {FARBEN['auf_akzent']}; background: {self.rand}; border-radius: 9px; "
                                    f"padding: 1px 8px; font-weight: 700; font-size: {GROESSE['mini']}px;")
        kopf.addWidget(self.l_status, 0, Qt.AlignVCenter)
        kopf.addStretch(1)
        for w in (self.l_nummer, self.l_meta, self.l_status):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        v.addLayout(kopf)
        self.l_meta.setVisible(bool(meta))
        v.addWidget(self.l_meta)                         # Kategorie/Zustand: eigene Zeile, bricht um (nichts ragt hinaus)
        self.l_hier = label("📍 Hier bist du gerade – der Ring ◎ in der 3D-Ansicht zeigt die Stelle.", "klein", wort=True)
        self.l_hier.setObjectName("pruef_hier")
        self.l_hier.setStyleSheet(f"color: {FARBEN['accent2']}; font-weight: 700;")
        self.l_hier.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.l_hier.hide()
        v.addWidget(self.l_hier)

        # --- Bild + Wunschtext
        mitte = QHBoxLayout() if not gross else QVBoxLayout()
        mitte.setSpacing(10)
        pfad, stelle = bild_des_eintrags(e)
        self.bild = None
        if pfad is not None:
            titel = f"{nummer}: " + _knapp(e.get("text", ""), 90)
            self.bild = _Vorschau(pfad, stelle, *((240, 150) if gross else (64, 64)), titel)
        tv = QVBoxLayout()
        tv.setSpacing(4)
        self.text = _Falttext(e.get("text", ""), "durchgestrichen" if e["status"] == "geprueft" else "text",
                              10 ** 6 if gross else TEXT_LANG, name="pruef_text",
                              stil=f"font-size: {GROESSE['text'] if gross else GROESSE['basis']}px;")
        tv.addWidget(self.text)
        if gross:
            if self.bild is not None:
                mitte.addWidget(self.bild, 0, Qt.AlignLeft)
            mitte.addLayout(tv)
        else:
            if self.bild is not None:
                mitte.addWidget(self.bild, 0, Qt.AlignTop)
            mitte.addLayout(tv, 1)
        v.addLayout(mitte)

        # --- Antwort bzw. Verlaufsnotiz der KI
        self.antwort = None
        if e.get("antwort"):
            wer = {"notiz": "KI (beim Abhaken)", "chat": "KI", "verlauf": f"KI zu v{e['version'] + 1}"}.get(e.get("antwort_quelle"), "KI")
            box = QFrame()
            box.setObjectName("pruef_antwort_box")
            box.setStyleSheet(f"QFrame#pruef_antwort_box {{ background: rgba(0, 229, 255, 14); border-left: 3px solid "
                              f"{FARBEN['cyan']}; border-radius: 4px; }}")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(8, 4, 6, 4)
            bl.setSpacing(2)
            w = label(f"↳ {wer}:", "klein")
            w.setStyleSheet(f"color: {FARBEN['cyan']}; font-weight: 700;")
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            bl.addWidget(w)
            self.antwort = _Falttext(e["antwort"], "dim", ANTWORT_LANG if gross else 140, name="pruef_antwort",
                                     stil=f"font-size: {GROESSE['basis'] if gross else GROESSE['klein']}px;")
            bl.addWidget(self.antwort)
            v.addWidget(box)

        # --- Knöpfe: Zur Stelle · Erledigt · Noch nicht umgesetzt
        knoepfe = QWidget()                               # bricht in schmalen Schubladen um statt seitlich hinauszuragen
        knoepfe.setObjectName("pruef_knoepfe")
        reihe = FlowLayout(knoepfe, 6)
        reihe.setContentsMargins(0, 0, 0, 0)
        geprueft = e["status"] == "geprueft"
        hat_stelle = bool(e.get("kamera") or e.get("punkt") or e.get("pose") or e.get("zustand"))
        self.b_springen = knopf("📍 Zur Stelle springen" if gross else "📍 Zur Stelle", "werkzeug",
                                lambda: self.gewaehlt.emit(self.e),
                                ("Zur Stelle springen", "Stellt in der 3D-Ansicht Blickwinkel, Zustand und Stellung wie beim "
                                 "Markieren wieder her; ein Ring ◎ zeigt den Punkt." if hat_stelle else
                                 "Wunsch ohne Stelle: öffnet das Modell in der 3D-Ansicht."))
        self.b_springen.setObjectName("pruef_springen")
        self.b_haken = knopf("↺ Haken zurück" if geprueft else "✓ Erledigt", "werkzeug",
                             lambda: self.abhaken.emit(self.e, not geprueft),
                             ("Haken zurücknehmen" if geprueft else "Erledigt abhaken",
                              "Du hast nachgesehen: der Wunsch ist umgesetzt. Abhaken kannst nur du – die KI meldet höchstens "
                              "„umgesetzt“." if not geprueft else "Der Wunsch gilt wieder als offen."))
        self.b_haken.setObjectName("pruef_haken")
        self.b_haken.setStyleSheet(f"color: {FARBEN['ok']};" if not geprueft else "")
        self.b_nicht = knopf("✗ Noch nicht umgesetzt" if gross else "✗ Noch nicht", "werkzeug",
                             lambda: self.nicht_umgesetzt.emit(self.e),
                             ("Noch nicht umgesetzt", "Öffnet das Wunschfeld mit Bezug auf diesen Wunsch – an derselben Stelle. "
                              "Du ergänzt, was noch fehlt, und speicherst ihn als neuen Wunsch an der gezeigten Version."))
        self.b_nicht.setObjectName("pruef_nicht")
        self.b_nicht.setStyleSheet(f"color: {FARBEN['bad']};")
        self.b_nicht.setVisible(not geprueft)
        for b in (self.b_springen, self.b_haken, self.b_nicht):
            if not gross:
                b.setStyleSheet(b.styleSheet() + f" padding: 2px 8px; font-size: {GROESSE['klein']}px;")
            reihe.addWidget(b)
        v.addWidget(knoepfe)
        karte(self, f"Wunsch aus v{e['version']}", ("Klick springt in der 3D-Ansicht an die Stelle – mit Blickwinkel, Zustand und "
                                                     "Stellung wie beim Markieren." if e.get("kamera") else
                                                     "Klick öffnet das Modell in der 3D-Ansicht."))

    def _stil(self):
        breite = 3 if self.aktiv else (1 if not self.gross else 2)
        farbe = FARBEN["accent"] if self.aktiv else self.rand
        hg = "rgba(255, 138, 42, 30)" if self.aktiv else "rgba(23, 18, 51, 170)"
        self.setStyleSheet(f"QFrame#pruef_eintrag {{ background: {hg}; border: {breite}px solid {farbe}; border-radius: 10px; }} "
                           "QFrame#pruef_eintrag:hover { background: rgba(0, 229, 255, 26); }")

    def setze_aktiv(self, an: bool):
        """Hervorheben: zu diesem Eintrag ist die 3D-Ansicht gerade gesprungen."""
        if an != self.aktiv:
            self.aktiv = an
            self._stil()
        self.l_hier.setVisible(an and self.gross)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.gewaehlt.emit(self.e)
        super().mousePressEvent(ev)


class PrueflisteWidget(QWidget):
    """Liste der Prüf-Einträge.

    ``gross=True`` (3D-Schublade „Zu prüfen“): Zählerzeile statt Klappkopf, kein eigener Rollbereich (die Schublade rollt),
    große Einträge; geprüfte stehen eingeklappt am Ende. Sonst (Entscheiden): Klappkopf und Rollbereich bis ``max_hoehe``."""

    gewaehlt = Signal(dict)
    abhaken = Signal(dict, bool)
    nicht_umgesetzt = Signal(dict)
    umgeklappt = Signal(bool)                            # Liste auf/zu (Entscheiden: Bild macht dann Platz)

    def __init__(self, kompakt: bool = True, titel: str = "✔ Prüfliste – deine Wünsche zu früheren Versionen", max_hoehe: int = 320,
                 gross: bool = False):
        super().__init__()
        self.setObjectName("pruefliste")
        self.kompakt = kompakt
        self.gross = gross
        self.eintraege: list[dict] = []
        self.karten: list[PruefEintrag] = []
        self._aktiv: dict | None = None
        self._geprueft_offen = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8 if gross else 6)
        self.b_kopf = knopf(titel, "werkzeug", checkbar=True, klick=lambda an: self.aufklappen(an),
                            tip=("Prüfliste", "Was du zu den Vorversionen geschrieben hast – zum gezielten Nachsehen, ob es umgesetzt ist."))
        self.b_kopf.setObjectName("pruef_kopf")
        self._titel = titel
        v.addWidget(self.b_kopf)
        self.zaehler = label("", None, wort=True)          # nur gross: „✔ 3 zu prüfen · 2 offen · 1 laut KI umgesetzt“
        self.zaehler.setObjectName("pruef_zaehler")
        v.addWidget(self.zaehler)
        self.b_kopf.setVisible(not gross)
        self.zaehler.setVisible(gross)
        innen = QWidget()
        innen.setObjectName("pruef_innen")
        innen.setStyleSheet("QWidget#pruef_innen { background: transparent; }")
        self.lay = QVBoxLayout(innen)
        self.lay.setContentsMargins(0, 0, 0 if gross else 6, 0)
        self.lay.setSpacing(10 if gross else 6)
        self.max_hoehe = max_hoehe
        if gross:
            self.liste = innen                               # (Name bleibt: „liste“ ist der sichtbare Inhalt)
            v.addWidget(innen)
        else:
            self.liste = QScrollArea()                       # viele Wünsche: rollen statt die Einträge zu quetschen
            self.liste.setWidgetResizable(True)
            self.liste.setFrameShape(QFrame.NoFrame)
            self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.liste.setStyleSheet("QScrollArea { background: transparent; }")
            self.liste.viewport().setAutoFillBackground(False)
            self.liste.setWidget(innen)
            v.addWidget(self.liste)
        self.b_kopf.setChecked(True)
        self.hide()

    # ---------- Inhalt
    def setze(self, eintraege: list[dict], zahlen: dict | None = None):
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.eintraege = list(eintraege)
        self.karten = []
        self.b_geprueft = None
        self._fertig_karten: list[PruefEintrag] = []
        alt = [e for e in self.eintraege if not e.get("neu")]
        neu = [e for e in self.eintraege if e.get("neu")]
        for gruppe, ueber in ((alt, None), (neu, "Neu zu dieser Version (noch nicht abgeschickt)")):
            if gruppe and ueber and alt:
                u = label(ueber, "klein")
                u.setStyleSheet(f"color: {FARBEN['dim']}; font-weight: 700;")
                self.lay.addWidget(u)
            sortiert = sorted(gruppe, key=lambda e: (REIHENFOLGE[e["status"]], e["version"], e.get("nr") or 0))
            fertig = [e for e in sortiert if e["status"] == "geprueft"] if self.gross else []
            for e in sortiert:
                if e in fertig:
                    continue
                self._karte(e)
            if fertig:                                       # geprüfte: eingeklappt am Ende, damit das Offene oben steht
                self.b_geprueft = knopf("", "leise", checkbar=True, klick=lambda an: self._geprueft_zeigen(an))
                self.b_geprueft.setObjectName("pruef_geprueft_kopf")
                self.lay.addWidget(self.b_geprueft, 0, Qt.AlignLeft)
                self._fertig_karten = [self._karte(e) for e in fertig]
                self._geprueft_zeigen(self._geprueft_offen)
        self.lay.addStretch(1)
        innen = self.liste.widget() if isinstance(self.liste, QScrollArea) else self.liste
        innen.adjustSize()
        if isinstance(self.liste, QScrollArea):
            # höchstens max_hoehe, aber nie Mindesthöhe fürs Fenster erzwingen (sonst wächst das ganze Fenster mit)
            self.liste.setMinimumHeight(min(70, self.max_hoehe))
            self.liste.setMaximumHeight(min(self.max_hoehe, max(70, innen.sizeHint().height() + 4)))
        z = zahlen if zahlen is not None else _zahlen(self.eintraege)
        self.b_kopf.setText(f"{self._titel}  ({kopf_text(z)})" if zahlen else self._titel)
        rest = kopf_text({"offen": z.get("offen", 0), "umgesetzt": z.get("umgesetzt", 0)})
        n = zu_pruefen(z)
        self.zaehler.setText(f"{zaehler_text(z)}" + (f"  ·  {rest}" if n else ""))
        self.zaehler.setStyleSheet(f"font-size: {GROESSE['gross']}px; font-weight: 800; color: "
                                   f"{FARBEN['warn'] if n else FARBEN['ok']};")
        self.setVisible(bool(self.eintraege))
        self.aufklappen(self.b_kopf.isChecked())
        self.aktiv_setzen(self._aktiv)

    def _karte(self, e: dict) -> PruefEintrag:
        k = PruefEintrag(e, self.kompakt, gross=self.gross)
        k.gewaehlt.connect(self.gewaehlt)
        k.abhaken.connect(self.abhaken)
        k.nicht_umgesetzt.connect(self.nicht_umgesetzt)
        self.lay.addWidget(k)
        self.karten.append(k)
        return k

    def _geprueft_zeigen(self, an: bool):
        self._geprueft_offen = bool(an)
        fertig = getattr(self, "_fertig_karten", [])
        if self.b_geprueft is not None:
            self.b_geprueft.setChecked(bool(an))
            self.b_geprueft.setText(("▾ " if an else "▸ ") + f"☑ {len(fertig)} schon geprüft")
        for k in fertig:
            k.setVisible(bool(an))

    def aktiv_setzen(self, e: dict | None):
        """Hebt den Eintrag hervor, zu dem die 3D-Ansicht gerade gesprungen ist (None = keiner)."""
        self._aktiv = e
        for k in self.karten:
            k.setze_aktiv(gleich(k.e, e))
            if gleich(k.e, e) and k.isHidden() and k.e["status"] == "geprueft":
                self._geprueft_zeigen(True)

    def karte_zu(self, e: dict) -> PruefEintrag | None:
        return next((k for k in self.karten if gleich(k.e, e)), None)

    def aufklappen(self, an: bool):
        if self.gross:
            an = True
        if self.b_kopf.isChecked() != bool(an):
            self.b_kopf.setChecked(bool(an))
        self.liste.setVisible(bool(an))
        t = self.b_kopf.text().lstrip("▾▸ ")
        self.b_kopf.setText(("▾ " if an else "▸ ") + t)
        self.umgeklappt.emit(bool(an) and bool(self.eintraege))


def _zahlen(liste: list[dict]) -> dict:
    z = {"offen": 0, "umgesetzt": 0, "geprueft": 0}
    for e in liste:
        if not e.get("neu"):
            z[e["status"]] += 1
    return z


class PruefKachel(QWidget):
    """Eigene Kachel „✔ Zu prüfen“ in der rechten Spalte der 3D-Ansicht, direkt unter „Deine Wünsche“.

    Zeigt den Zähler („✔ 3 zu prüfen“ und aus welchen Versionen). Ist alles geprüft, schrumpft sie auf eine Zeile
    „alles geprüft ✓“. Ohne Wünsche zu früheren Versionen ist sie ausgeblendet. Klick öffnet die Schublade „Zu prüfen“."""

    def __init__(self, klick=None):
        super().__init__()
        from app.ui.panel_stil import HauptKachel
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.kachel = HauptKachel("✔", "Zu prüfen", "", klick)
        self.kachel.setObjectName("pruef_kachel")
        self.kachel.setMinimumHeight(58)                  # schlanker als die großen Kacheln: die Spalte bleibt bei 1184 px ruhig
        self.kachel.layout().setContentsMargins(14, 8, 12, 8)
        self.kachel.info.setWordWrap(True)
        karte(self.kachel, "Zu prüfen", "Deine Wünsche zu früheren Versionen: ist das in dieser Version umgesetzt? "
              "Klick öffnet die Liste daneben – mit Bild, Antwort der KI und „Zur Stelle springen“.")
        v.addWidget(self.kachel)
        self.zahlen: dict = {}
        self.hide()

    def setze(self, eintraege: list[dict], zahlen: dict | None = None):
        z = zahlen if zahlen is not None else _zahlen(eintraege)
        self.zahlen = dict(z)
        alt = [e for e in eintraege if not e.get("neu")]
        n = zu_pruefen(z)
        if not alt:
            self.hide()
            return
        if n:
            vs = sorted({e["version"] for e in alt if e["status"] != "geprueft"})
            teile = [f"{z['offen']} offen"] if z.get("offen") else []
            if z.get("umgesetzt"):
                teile.append(f"{z['umgesetzt']} laut KI umgesetzt")
            self.kachel.titel.setText(f"✔ {n} zu prüfen")
            self.kachel.setze_info(" · ".join(teile + ["aus " + ", ".join(f"v{x}" for x in vs)]), "warn")
            self.kachel.info.show()
            self.kachel.setMinimumHeight(58)
            self.kachel.setMaximumHeight(16777215)
        else:
            self.kachel.titel.setText("Zu prüfen: alles geprüft ✓")
            self.kachel.setze_info("")
            self.kachel.info.hide()
            self.kachel.setMinimumHeight(44)
            self.kachel.setMaximumHeight(48)
        self.show()

    def setze_gewaehlt(self, an: bool):
        self.kachel.setze_gewaehlt(an)

    def info_text(self) -> str:
        return self.kachel.titel.text() + ("\n" + self.kachel.info.text() if not self.kachel.info.isHidden() else "")
