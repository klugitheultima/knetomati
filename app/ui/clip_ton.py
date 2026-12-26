"""Ton am 3D-Clip (AU4): Töne aus „Ton kneten“ an Clips hängen und beim Abspielen synchron hören.

- ``ClipTon`` hört auf den Clip-Stand des Viewers (``Ansicht3D.clip_stand``, ca. alle 120 ms) und rechnet dazwischen
  mit einem feinen Takt (15 ms) die Clipzeit weiter. Jedes Ereignis aus ``beilagen/ton.json`` (``clip`` + ``zeit_s``)
  löst genau einmal je Durchlauf aus – auch bei Schleife (🔁) in jedem neuen Durchlauf.
  - ``einmal``: spielt eine Variante (zufällig) einmal.
  - ``start``: startet die Schleife ``loop_id`` (läuft sie schon, bleibt sie). Mit ``loop_start_sample``/``loop_end_sample``
    spielt sie vom Anfang und wiederholt danach nur diesen Bereich.
  - ``stop``: beendet die Schleife ``loop_id``. Gehört der Stop zu einem anderen Ton als der Start, spielt dieser einmal
    (Auslauf).
  - Pause, Ziehen am Zeitregler, Stopp, anderer Clip, Seitenwechsel und 🔇 beenden alle Töne. Läuft ein Clip einmal bis
    zum Ende, klingen einzelne Töne aus, Schleifen enden.
- Wiedergabe über ``app.ui.ton.spieler.Spieler`` (QtMultimedia) wie in der Ton-Welt. Offscreen (Tests,
  ``--offscreen-test``) oder mit ``KNETOMATI_STUMM=1`` entstehen keine Spieler: alles läuft stumm, die Auslösungen
  stehen in ``protokoll`` (Signal ``ausgeloest``).
- AU5: Ereignisse mit ``zustand`` statt Clip spielen beim **Umschalten des Zustands** (``zustand_wechsel``): Zustands-
  Chips der Clip-Leiste (Quelle ``leiste``) bzw. Schadenszustand im Prüfstand (Quelle ``pruefstand``). Verglichen wird
  über ``ton_clip.zustand_kandidaten`` (id, Name, ``zustand``; „Ruhe“ = „intakt“). ``einmal`` spielt beim Betreten,
  ``start`` startet eine Schleife, die läuft, solange der Zustand gilt (Dauerbetrieb), ``stop`` beendet eine Schleife
  (anderer Ton: Auslauf). Gleicher Zustand noch einmal: nichts. Ein Clip stoppt diese Töne nicht; Seitenwechsel, 🔇,
  neues Modell und das Schließen des Prüfstands schon.
- ``TonKnoepfe``: „🔊“ am Clip (Zahl der Töne; Klick: Menü mit Probehören, Ändern, „In Ton kneten öffnen“, Entfernen,
  „Ton zuordnen …“) und „🔈 Ton an / 🔇 Ton aus“ unter der Bühne zum Stummschalten (gemerkt; nur sichtbar, wenn die
  Version Clip-Töne hat). ``TonZuordnenDialog``: Ton, Clip, Zeitpunkt, Art, Knoten –
  geschrieben über ``core/dienste/ton_clip.ton_an_clip``.
"""
from __future__ import annotations

import html
import math
import os
import random
import re
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QHBoxLayout, QMenu, QSizePolicy, QWidget

from app import kern, merker
from app.theme import FARBEN
from app.ui.bausteine import Segment, knopf, label
from app.ui.hovercard import karte
from app.ui.ton.dialoge import _Basis

TAKT_MS = 15
EINMAL_MAX = 24             # so viele Einmal-Spieler höchstens (je Ereignis und Variante einer)
ART_KNOEPFE = (("einmal", "▶ einmal"), ("start", "🔁 Schleife an"), ("stop", "⏹ Schleife aus"))
ART_ERKLAERUNG = {
    "einmal": "Spielt den Ton einmal, wenn der Clip an dieser Stelle ist (z. B. Tür knallt, Schritt).",
    "start": "Startet eine Schleife, die weiterläuft, bis ein „Schleife aus“ mit demselben Ton kommt oder der Clip "
             "endet (z. B. Motor, Förderband).",
    "stop": "Beendet die Schleife dieses Tons an dieser Stelle. Ist es ein anderer Ton, spielt er einmal als Auslauf.",
}
MERKER_STUMM = "clip_ton_stumm"


def ausgabe_moeglich() -> bool:
    """Echte Wiedergabe nur mit Bildschirm (nicht offscreen) und ohne KNETOMATI_STUMM."""
    if os.environ.get("KNETOMATI_STUMM", "").strip() not in ("", "0"):
        return False
    return QGuiApplication.platformName() not in ("offscreen", "minimal")


def _sek(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


class ClipTon(QObject):
    """Spielt die Töne der gezeigten Version synchron zu den Clips der 3D-Ansicht."""

    ausgeloest = Signal(dict)     # {id, art, clip, zeit_s, datei, stumm, aktion: spielen|schleife_an|schleife_aus|nichts}
    geaendert = Signal()          # Ereignisse neu geladen (Knöpfe/Marken neu zeichnen)
    stumm_geaendert = Signal(bool)

    def __init__(self, ansicht, parent=None, ausgabe: bool | None = None):
        super().__init__(parent)
        self.ausgabe = ausgabe_moeglich() if ausgabe is None else bool(ausgabe)
        self.stumm = bool(merker.wert(MERKER_STUMM, False))
        self.plan: dict = {"clips": {}, "zustaende": {}, "fehlt": []}
        self.fuer: tuple | None = None                 # (projekt, bereich, modell, version)
        self.protokoll: list[dict] = []                # letzte Auslösungen (für Tests und Fehlersuche)
        self._clip: str | None = None
        self._dauer = 0.0
        self._schleife = False
        self._pos = 0.0                                # verarbeitete Clipzeit, „abgewickelt“ (Durchlauf × Dauer + Zeit)
        self._anker = (0.0, 0.0, 1.0)                  # (abgewickelte Zeit, monotonic, Tempo) der letzten Meldung
        self._einmal: dict[tuple, object] = {}         # (Ereignis-ID, Datei) -> Spieler
        self._schleifen: dict[str, tuple] = {}         # loop_id -> (Spieler, tid)
        self._z_einmal: dict[tuple, object] = {}       # AU5: Zustands-Töne (eigene Spieler, ein Clip stoppt sie nicht)
        self._z_schleifen: dict[str, tuple] = {}       # loop_id -> (Spieler, tid, Quelle)
        self._z_stand: dict[str, frozenset] = {}       # Quelle (leiste|pruefstand) -> Schlüssel des aktuellen Zustands
        self._takt = QTimer(self)
        self._takt.setInterval(TAKT_MS)
        self._takt.timeout.connect(self._schritt)
        ansicht.clip_stand.connect(self._stand)

    # ---------- Daten ----------
    def laden(self, projekt: str | None, bereich: str | None, modell: str | None, version: int | None):
        """Ereignisse der Version lesen (leer ohne Modell). Laufende Töne enden."""
        self.alles_stopp()
        self._clip = None
        self._takt.stop()
        for sp in list(self._einmal.values()) + list(self._z_einmal.values()):
            sp.deleteLater()
        self._einmal = {}
        self._z_einmal = {}
        self._z_stand = {}
        self.fuer = (projekt, bereich, modell, version) if projekt and bereich and modell and version is not None else None
        if self.fuer is None:
            self.plan = {"clips": {}, "zustaende": {}, "fehlt": []}
        else:
            self.plan = kern.wert("ton_clip.wiedergabe", projekt, bereich, modell, version,
                                  standard={"clips": {}, "zustaende": {}, "fehlt": []}) or \
                {"clips": {}, "zustaende": {}, "fehlt": []}
        self.geaendert.emit()

    def neu_laden(self):
        self.laden(*(self.fuer or (None, None, None, None)))

    def ereignisse(self, clip: str | None) -> list[dict]:
        return list((self.plan.get("clips") or {}).get(clip or "", []))

    def anzahl(self) -> dict[str, int]:
        return {c: len(l) for c, l in (self.plan.get("clips") or {}).items() if l}

    def hat_toene(self) -> bool:
        return bool(self.anzahl()) or bool(self.zustand_anzahl())

    def zustand_anzahl(self) -> dict[str, int]:
        """AU5: {zustand: Zahl der Töne} der Version."""
        return {z: len(l) for z, l in (self.plan.get("zustaende") or {}).items() if l}

    def zustand_ereignisse(self, zustand) -> list[dict]:
        """AU5: Ereignisse, die zu einem Zustand (Eintrag aus zustaende.ermitteln oder Name) gehören."""
        from core.dienste.ton_clip import zustand_kandidaten, zustand_schluessel
        k = zustand_kandidaten(zustand)
        return [e for z, l in (self.plan.get("zustaende") or {}).items() if zustand_schluessel(z) in k for e in l]

    def stumm_setzen(self, an: bool):
        self.stumm = bool(an)
        merker.setze(MERKER_STUMM, self.stumm)
        if self.stumm:
            self.alles_stopp()
        self.stumm_geaendert.emit(self.stumm)

    def laeuft(self) -> list[str]:
        """IDs der gerade klingenden Schleifen (für Tests)."""
        return list(self._schleifen)

    # ---------- Takt ----------
    def _stand(self, st: dict):
        name = st.get("name") or ""
        if st.get("ende") and name and name == self._clip:          # einmal bis zum Ende: Rest auslösen, Schleifen aus
            self._bis(float(st.get("dauer") or self._dauer), mit_ende=True)
            self._takt.stop()
            self._clip = None
            self._schleifen_stopp()
            return
        if not name or not st.get("laeuft"):                          # Pause, Regler gezogen, Stopp
            if self._clip is not None or self._schleifen:
                self.clip_stopp()
            self._clip = None
            self._takt.stop()
            return
        zeit, dauer = float(st.get("zeit") or 0.0), float(st.get("dauer") or 0.0)
        tempo = float(st.get("tempo") or 1.0) or 1.0
        self._schleife = bool(st.get("schleife"))
        jetzt = time.monotonic()
        if name != self._clip:
            if self._clip is not None:
                self.clip_stopp()
            self._clip, self._dauer = name, dauer
            self._pos = -1e-6 if zeit < 0.02 else zeit                 # vom Anfang: auch Töne bei 0 s
            self._anker = (max(zeit, 0.0), jetzt, tempo)
        else:
            self._dauer = dauer or self._dauer
            k = 0
            d = self._dauer
            if d > 0 and self._schleife:                               # in welchem Durchlauf steht der Viewer?
                k = math.floor(max(self._pos, 0.0) / d)
                lokal = self._pos - k * d
                if zeit < lokal - 0.25:                                 # er ist schon wieder vorn: neuer Durchlauf
                    k += 1
                elif lokal < 0.25 and zeit > d - 0.25 and k > 0:        # unser Takt war schon drüber, er noch nicht
                    k -= 1
            self._anker = (k * d + zeit, jetzt, tempo)
        self._schritt()
        if not self._takt.isActive():
            self._takt.start()

    def _schritt(self):
        if self._clip is None:
            self._takt.stop()
            return
        u0, t0, tempo = self._anker
        u = u0 + (time.monotonic() - t0) * tempo
        if not self._schleife and self._dauer > 0:
            u = min(u, self._dauer)
        self._bis(u)

    def _bis(self, u: float, mit_ende: bool = False):
        """Alle Ereignisse des Clips zwischen der verarbeiteten Zeit und ``u`` (abgewickelt) auslösen."""
        if self._clip is None:
            return
        if u <= self._pos:
            if self._pos - u > 0.5:                                      # deutlich zurück: gesprungen, nichts nachholen
                self._pos = u
            return
        liste = self.ereignisse(self._clip)
        d = self._dauer
        if liste:
            if d > 0 and self._schleife:
                erster, letzter = math.floor(max(self._pos, 0.0) / d), math.floor(u / d)
                durchlaeufe = range(max(0, erster), letzter + 1)
            else:
                durchlaeufe = range(0, 1)
            for k in durchlaeufe:
                for e in liste:
                    t = k * d + float(e.get("zeit_s") or 0.0)
                    if self._pos < t <= u + (1e-6 if mit_ende else 0.0):
                        self._ausloesen(e)
        self._pos = u

    # ---------- Wiedergabe ----------
    def _ausloesen(self, e: dict):
        art = e.get("art") or "einmal"
        datei = random.choice(e["lokal"]) if e.get("lokal") else None
        aktion = "nichts"
        if art == "einmal":
            aktion = "spielen" if datei else "nichts"
        elif art == "start":
            lid = e.get("loop_id") or e.get("id")
            aktion = "nichts" if lid in self._schleifen else ("schleife_an" if datei else "nichts")
        elif art == "stop":
            aktion = "schleife_aus"
        eintrag = {"id": e.get("id"), "art": art, "clip": self._clip, "zeit_s": e.get("zeit_s"), "datei": datei,
                   "stumm": self.stumm, "aktion": aktion, "loop_id": e.get("loop_id")}
        self.protokoll = (self.protokoll + [eintrag])[-200:]
        if not self.stumm:
            if art == "einmal" and datei:
                self._einmal_spielen(e, datei)
            elif art == "start" and datei and aktion == "schleife_an":
                self._schleife_an(e, datei)
            elif art == "stop":
                self._schleife_aus(e, datei)
        self.ausgeloest.emit(eintrag)

    def _spieler(self):
        if not self.ausgabe:
            return None
        try:
            from app.ui.ton.spieler import Spieler
            sp = Spieler(self)
        except Exception:  # noqa: BLE001 – ohne Wiedergabe geht es stumm weiter
            self.ausgabe = False
            return None
        if not sp.verfuegbar:
            self.ausgabe = False
            sp.deleteLater()
            return None
        return sp

    def _einmal_spielen(self, e: dict, datei: str, ablage: dict | None = None):
        ablage = self._einmal if ablage is None else ablage
        key = (e.get("id"), datei)
        sp = ablage.get(key)
        if sp is None:
            if len(ablage) >= EINMAL_MAX:
                return
            sp = self._spieler()
            if sp is None:
                return
            sp.laden(datei)
            ablage[key] = sp
        sp.stop()
        sp.abspielen()

    def _schleife_an(self, e: dict, datei: str):
        lid = e.get("loop_id") or e.get("id")
        self._schleifen[lid] = (self._schleife_spieler(e, datei), e.get("tid"))

    def _schleife_spieler(self, e: dict, datei: str):
        """Spieler für eine Schleife (None ohne Ausgabe: dann wird die Schleife nur gemerkt, Tests sehen sie)."""
        sp = self._spieler()
        if sp is None:
            return None
        sp.laden(datei)
        sp.schleife = True
        sp.bereich = None
        sp.abspielen()                                                  # Anlauf von vorn …
        sp.bereich = e.get("bereich_s")                                 # … danach nur der Schleifenbereich
        return sp

    def _schleife_aus(self, e: dict, datei: str | None):
        lid = e.get("loop_id") or e.get("id")
        sp, tid = self._schleifen.pop(lid, (None, None))
        if sp is not None:
            sp.stop()
            sp.deleteLater()
        if datei and tid is not None and e.get("tid") and e.get("tid") != tid:
            self._einmal_spielen(e, datei)                               # anderer Ton: Auslauf

    def _schleifen_stopp(self):
        for sp, _tid in self._schleifen.values():
            if sp is not None:
                sp.stop()
                sp.deleteLater()
        self._schleifen = {}

    def clip_stopp(self):
        """Töne der Clips aus (Pause, Ziehen, Stopp, anderer Clip) – Zustands-Töne laufen weiter."""
        for sp in self._einmal.values():
            sp.stop()
        self._schleifen_stopp()

    def alles_stopp(self):
        """Alle Töne aus (Seitenwechsel, 🔇, neues Modell) – auch die der Zustände."""
        self.clip_stopp()
        for sp in self._z_einmal.values():
            sp.stop()
        self._z_schleifen_stopp()

    def laeuft_zustand(self) -> list[str]:
        """AU5: loop_ids der gerade klingenden Zustands-Schleifen (für Tests)."""
        return list(self._z_schleifen)

    # ---------- AU5: Zustände ----------
    def _z_schleifen_stopp(self, quelle: str | None = None, ausser: set | None = None):
        for lid in [l for l, (_sp, _t, q) in self._z_schleifen.items()
                    if (quelle is None or q == quelle) and l not in (ausser or set())]:
            sp, _tid, _q = self._z_schleifen.pop(lid)
            if sp is not None:
                sp.stop()
                sp.deleteLater()

    def zustand_merken(self, quelle: str, zustand):
        """Zustand als „aktuell“ merken, ohne etwas abzuspielen (z. B. beim Öffnen des Prüfstands)."""
        from core.dienste.ton_clip import zustand_kandidaten
        self._z_stand[quelle] = frozenset(zustand_kandidaten(zustand))

    def zustand_ende(self, quelle: str):
        """Die Zustände dieser Quelle gelten nicht mehr (Prüfstand zu): ihre Schleifen enden."""
        self._z_schleifen_stopp(quelle)
        self._z_stand.pop(quelle, None)

    def zustand_wechsel(self, quelle: str, zustand) -> list[dict]:
        """Zustand umgeschaltet (``zustand``: Eintrag aus zustaende.ermitteln bzw. Name des Prüfstand-Zustands).
        Spielt die Ereignisse dieses Zustands; Schleifen des vorigen Zustands derselben Quelle enden, außer der neue
        Zustand startet dieselbe Schleife. Rückgabe: die ausgelösten Protokolleinträge."""
        from core.dienste.ton_clip import zustand_kandidaten
        k = frozenset(zustand_kandidaten(zustand))
        if self._z_stand.get(quelle) == k:
            return []
        self._z_stand[quelle] = k
        liste = self.zustand_ereignisse(zustand)
        bleiben = {e.get("loop_id") or e.get("id") for e in liste if e.get("art") == "start"}
        self._z_schleifen_stopp(quelle, ausser=bleiben)
        out = []
        for e in liste:
            out.append(self._zustand_ausloesen(e, quelle))
        return out

    def _zustand_ausloesen(self, e: dict, quelle: str) -> dict:
        art = e.get("art") or "einmal"
        datei = random.choice(e["lokal"]) if e.get("lokal") else None
        lid = e.get("loop_id") or e.get("id")
        if art == "einmal":
            aktion = "spielen" if datei else "nichts"
        elif art == "start":
            aktion = "nichts" if (lid in self._z_schleifen or not datei) else "schleife_an"
        else:
            aktion = "schleife_aus"
        eintrag = {"id": e.get("id"), "art": art, "clip": None, "zustand": e.get("zustand"), "quelle": quelle,
                   "zeit_s": None, "datei": datei, "stumm": self.stumm, "aktion": aktion, "loop_id": e.get("loop_id")}
        self.protokoll = (self.protokoll + [eintrag])[-200:]
        if not self.stumm:
            if aktion == "spielen":
                self._einmal_spielen(e, datei, self._z_einmal)
            elif aktion == "schleife_an":
                self._z_schleifen[lid] = (self._schleife_spieler(e, datei), e.get("tid"), quelle)
            elif aktion == "schleife_aus":
                sp, tid, _q = self._z_schleifen.pop(lid, (None, None, None))
                if sp is not None:
                    sp.stop()
                    sp.deleteLater()
                if datei and tid is not None and e.get("tid") and e.get("tid") != tid:
                    self._einmal_spielen(e, datei, self._z_einmal)        # anderer Ton: Auslauf
        self.ausgeloest.emit(eintrag)
        return eintrag

    def probe(self, e: dict):
        """Ein Ereignis einmal vorhören (Menü „▶ Probehören“) – auch ohne laufenden Clip."""
        datei = random.choice(e["lokal"]) if e.get("lokal") else None
        self.protokoll = (self.protokoll + [{"id": e.get("id"), "art": "probe", "datei": datei, "stumm": self.stumm,
                                             "aktion": "probe"}])[-200:]
        if datei and not self.stumm:
            self._einmal_spielen(e, datei)


# ---------------------------------------------------------------------------------------------- Knöpfe am Clip
class TonKnoepfe(QObject):
    """„🔊“ am Clip und 🔇 in der Clip-Leiste. ``seite`` ist die 3D-Seite (Kontext, Fenster, Meldungen)."""

    def __init__(self, seite, clipleiste, ton: ClipTon):
        super().__init__(seite)
        self.seite, self.leiste, self.ton = seite, clipleiste, ton
        self.b_ton = knopf("🔊+", "werkzeug", self._klick)
        self.b_ton.setObjectName("clip_ton")
        self.b_stumm = knopf("🔈 Ton an", "werkzeug", checkbar=True, klick=lambda an: self.ton.stumm_setzen(bool(an)))
        self.b_stumm.setObjectName("clip_ton_stumm")
        self.b_stumm.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        karte(self.b_stumm, "Clip-Töne stumm", "Schaltet die Töne aus, die beim Abspielen der Clips und beim Umschalten "
              "der Zustände (z. B. Tür auf/zu, Schaden) mitlaufen – und wieder an. Die Zuordnung bleibt.", "",
              "Wird gemerkt, bis du wieder klickst.")
        self.b_stumm.setChecked(ton.stumm)
        self._stumm_anzeigen(ton.stumm)
        self.menue: QMenu | None = None
        ton.geaendert.connect(self.aktualisieren)
        ton.stumm_geaendert.connect(self._stumm_anzeigen)
        clipleiste.wahl.currentIndexChanged.connect(lambda _i: self.aktualisieren())
        clipleiste.ton_knoepfe(self.b_ton)          # 🔇 setzt die Seite unter die Bühne (neben „Rechte Taste“)
        self.aktualisieren()

    def clip(self) -> str | None:
        e = self.leiste.eintrag()
        return e["name"] if e and e.get("art") == "clip" else None

    def _stumm_anzeigen(self, an: bool):
        self.b_stumm.blockSignals(True)
        self.b_stumm.setChecked(bool(an))
        self.b_stumm.blockSignals(False)
        self.b_stumm.setText("🔇 Ton aus" if an else "🔈 Ton an")

    def aktualisieren(self):
        clip = self.clip()
        liste = self.ton.ereignisse(clip)
        an_clip = clip is not None and self.ton.fuer is not None
        self.b_ton.setVisible(an_clip)
        self.b_stumm.setVisible((an_clip and self.ton.hat_toene()) or (self.ton.fuer is not None
                                                                         and bool(self.ton.zustand_anzahl())))
        n = len(liste)
        self.b_ton.setText(f"🔊 {n}" if n else "🔊+")
        self.b_ton.setStyleSheet(f"color: {FARBEN['cyan']}; font-weight: 700;" if n else f"color: {FARBEN['dim']};")
        if n:
            zeilen = "\n".join("• " + kern.wert("ton_clip.ereignis_text", e, e.get("name", ""), standard=e.get("id", ""))
                               for e in liste)
            karte(self.b_ton, f"Ton zu „{clip}“", f"Beim Abspielen hörst du:\n{zeilen}", "",
                  "Klick: Probehören, ändern, in „Ton kneten“ öffnen oder einen weiteren Ton zuordnen."
                  + ("\nGerade stumm (🔇)." if self.ton.stumm else ""))
        else:
            karte(self.b_ton, "Ton zuordnen", "Diesem Clip einen Ton aus „Ton kneten“ geben – z. B. ein Knarzen, wenn die "
                  "Tür aufgeht. Er spielt dann beim Abspielen genau an der Stelle mit.", "",
                  "Klick öffnet die Auswahl: Ton, Zeitpunkt, einmal oder als Schleife.")
        self.leiste.ton_marken([float(e.get("zeit_s") or 0.0) for e in liste])
        self.leiste.ton_markieren(self.ton.anzahl())

    # ---------- Menü ----------
    def _klick(self):
        if not self.ton.ereignisse(self.clip()):
            self.zuordnen()
            return
        m = self.menue_bauen()
        m.exec(self.b_ton.mapToGlobal(self.b_ton.rect().bottomLeft()))

    def menue_bauen(self) -> QMenu:
        clip = self.clip()
        m = QMenu(self.b_ton)
        m.setObjectName("clip_ton_menue")
        kopf = m.addAction(f"Töne zu „{clip}“")
        kopf.setEnabled(False)
        for e in self.ton.ereignisse(clip):
            text = kern.wert("ton_clip.ereignis_text", e, e.get("name", ""), standard=e.get("id", ""))
            u = m.addMenu(("🔊 " if e.get("lokal") else "⚠ ") + text)
            u.setObjectName(f"clip_ton_{e.get('id')}")
            a = u.addAction("▶  Probehören")
            a.setEnabled(bool(e.get("lokal")))
            a.triggered.connect(lambda _=False, e=e: self.ton.probe(e))
            u.addAction("✏️  Ändern …").triggered.connect(lambda _=False, e=e: self.zuordnen(e))
            a = u.addAction("🔊  In „Ton kneten“ öffnen")
            a.setEnabled(bool(e.get("tid")))
            a.triggered.connect(lambda _=False, e=e: self.zum_ton(e))
            u.addAction("🗑  Entfernen").triggered.connect(lambda _=False, e=e: self.entfernen(e))
        m.addSeparator()
        m.addAction("➕  Ton zuordnen …").triggered.connect(lambda: self.zuordnen())
        self.menue = m
        return m

    # ---------- Aktionen ----------
    def zum_ton(self, e: dict) -> bool:
        """Zum Ton-Objekt in der Ton-Welt (Ton-Detail)."""
        tid = e.get("tid")
        f = getattr(self.seite, "fenster", None)
        if not tid or f is None or not hasattr(f, "ton_oeffnen"):
            return False
        self.ton.alles_stopp()
        f.ton_oeffnen(tid)
        return True

    def entfernen(self, e: dict) -> dict | None:
        p, b, mo, v = self.ton.fuer or (None, None, None, None)
        if p is None:
            return None
        ok, erg = kern.rufe("ton_clip.ton_an_clip", p, b, mo, v, entfernen=[e.get("id")])
        if ok:
            self.seite._meld(f"Ton „{e.get('name', '')}“ vom Clip entfernt.")
        else:
            self.seite._meld(f"Nicht entfernt: {erg}", ok=False)
        self.ton.neu_laden()
        return erg if ok else None

    def dialog(self, e: dict | None = None) -> "TonZuordnenDialog | None":
        if self.ton.fuer is None:
            return None
        e_ = self.leiste.eintrag() or {}
        zeit = float((self.leiste.stand() or {}).get("zeit") or 0.0)
        knoten = ""
        bw = getattr(self.seite, "bewegung", None)
        if bw is not None and getattr(bw, "aktiv", False):               # im Prüfstand gewähltes Gelenk als Vorgabe
            knoten = str(getattr(bw, "gewaehlt", "") or "")
        return TonZuordnenDialog(self.seite, self.ton.fuer, [x["name"] for x in self.leiste.eintraege
                                                              if x.get("art") == "clip"],
                                 e_.get("name"), zeit, knoten, ereignis=e)

    def zuordnen(self, e: dict | None = None):
        d = self.dialog(e)
        if d is None:
            return None
        if d.exec():
            self.nach_dialog(d)
        return d

    def nach_dialog(self, d: "TonZuordnenDialog") -> dict | None:
        erg = d.ergebnis
        if not erg:
            return None
        # AU5: der Hinweis „abgenommen – erst mit der nächsten Bereitstellung“ stand schon im Dialog
        warnungen = [w for w in erg.get("warnungen") or [] if w != getattr(d, "hinweis_abgenommen", None)]
        if warnungen:
            self.seite._meld("Ton zugeordnet – Hinweis: " + "; ".join(warnungen), ok=False)
        else:
            self.seite._meld("Ton zugeordnet – spielt beim Abspielen des Clips mit."
                             + (" Ins Paket kommt er mit der nächsten Bereitstellung." if erg.get("warnungen") else ""))
        self.ton.neu_laden()
        return erg


# ---------------------------------------------------------------------------------------------- Dialog
class TonZuordnenDialog(_Basis):
    """Ton (passende zuerst), Clip, Zeitpunkt, Art (einmal / Schleife an / Schleife aus), Knoten. Unten eine Ampel aus
    der Prüfung (``ton_an_clip(nur_pruefen=True)``): grün passt, gelb Hinweis (z. B. Zeit nach Clipende), rot Fehler."""

    def __init__(self, seite, fuer: tuple, clips: list[str], clip: str | None, zeit: float, knoten: str = "",
                 ereignis: dict | None = None):
        super().__init__(seite, "Ton ändern" if ereignis else "Ton zuordnen")
        self.setMinimumWidth(560)
        self.setObjectName("ton_zuordnen")
        self.seite, self.fuer, self.ereignis = seite, fuer, ereignis
        self.ergebnis: dict | None = None
        p, b, mo, v = fuer
        self._info = kern.wert("ton_clip.modell_info", seite.kontext.version_dir(), standard={}) or {}
        ereignis = ereignis or {}
        clip = ereignis.get("clip") or clip
        self.lay.insertWidget(0, label("Wähle einen Ton aus „Ton kneten“ und die Stelle im Clip, an der er erklingt. "
                                       "Beim Abspielen in der 3D-Ansicht hörst du ihn dann mit.", "dim", wort=True))
        # AU5: abgenommene/gelieferte Version – gleich sagen, dass die Beilage erst mit der nächsten Bereitstellung mitgeht
        self.hinweis_abgenommen = kern.wert("ton_clip.hinweis_abgenommen", seite.kontext.version_dir(), standard="") or ""
        self.hinweis = label(f"ℹ {self.hinweis_abgenommen}", "warn", wort=True)
        self.hinweis.setObjectName("tz_hinweis_abgenommen")
        self.hinweis.setVisible(bool(self.hinweis_abgenommen))
        self.lay.insertWidget(1, self.hinweis)
        # Ton
        self.toene = kern.wert("ton_clip.ton_auswahl", p, mo, clip, standard=[]) or []
        self.ton = QComboBox()
        self.ton.setObjectName("tz_ton")
        for t in self.toene:
            zusatz = [{"sfx": "Geräusch", "ambiente": "Ambiente", "musik": "Musik"}.get(t.get("art"), t.get("art", ""))]
            if t.get("laenge_s"):
                zusatz.append(f"{_sek(float(t['laenge_s']))} s")
            if (t.get("varianten") or 1) > 1:
                zusatz.append(f"{t['varianten']} Varianten")
            if t.get("schleife"):
                zusatz.append("mit Schleife")
            self.ton.addItem(("★ " if t["passt"] else "") + f"{t.get('name', t['id'])}  ·  " + " · ".join(zusatz),
                             t["id"])
        if ereignis.get("ton"):
            tid = str(ereignis["ton"]).split(":", 1)[-1]
            i = self.ton.findData(tid)
            if i >= 0:
                self.ton.setCurrentIndex(i)
        self.leer = label("Im Projekt gibt es noch keinen fertigen Ton. Lege ihn unter „🔊 Ton kneten“ an "
                          "(Datei hineinziehen oder „🎲 Geräusch erzeugen“) und komm dann hierher zurück.", "warn", wort=True)
        self.leer.setVisible(not self.toene)
        self.ton.setVisible(bool(self.toene))
        tz = QWidget()
        tl = QHBoxLayout(tz)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.addWidget(self.ton, 1)
        tl.addWidget(self.leer, 1)
        self.form.addRow("Ton", tz)
        # Clip
        self.clip = QComboBox()
        self.clip.setObjectName("tz_clip")
        for c in clips:
            d = (self._info.get("clips") or {}).get(c)
            self.clip.addItem(f"{c}" + (f"  ·  {_sek(float(d))} s" if d else ""), c)
        if clip and self.clip.findData(clip) >= 0:
            self.clip.setCurrentIndex(self.clip.findData(clip))
        self.form.addRow("Clip", self.clip)
        # Zeitpunkt
        self.zeit = QDoubleSpinBox()
        self.zeit.setObjectName("tz_zeit")
        self.zeit.setDecimals(2)
        self.zeit.setSingleStep(0.05)
        self.zeit.setSuffix(" s")
        self.zeit.setToolTip("Sekunden ab Clipanfang. Vorgabe: die Stelle, an der der Clip gerade steht.")
        self._zeit_grenze()
        self.zeit.setValue(float(ereignis.get("zeit_s") if ereignis.get("zeit_s") is not None else zeit))
        self.form.addRow("Zeitpunkt", self.zeit)
        # Art
        arten = [a for a, _t in ART_KNOEPFE]
        self.art = Segment([t for _a, t in ART_KNOEPFE], arten.index(ereignis.get("art", "einmal"))
                           if ereignis.get("art") in arten else 0, [ART_ERKLAERUNG[a] for a in arten])
        self.art.setObjectName("tz_art")
        self.art_text = label("", "klein", wort=True)
        self.form.addRow("Art", self.art)
        self.form.addRow("", self.art_text)
        # Knoten
        self.knoten = QComboBox()
        self.knoten.setObjectName("tz_knoten")
        self.knoten.setEditable(True)
        self.knoten.addItem("(ganzes Modell)", "")
        for pf in self._info.get("pfade") or []:
            self.knoten.addItem(pf, pf)
        kn = str(ereignis.get("knoten") if ereignis else knoten or "")
        if kn:
            i = self.knoten.findData(kn)
            if i < 0:
                i = next((j for j in range(self.knoten.count())
                          if str(self.knoten.itemData(j) or "").split("/")[-1] == kn.split("/")[-1]), -1)
            if i >= 0:
                self.knoten.setCurrentIndex(i)
            else:
                self.knoten.setEditText(kn)
        self.knoten.setToolTip("Wo im Modell der Ton herkommt (für 3D-Klang im Spiel). Leer = ganzes Modell.")
        self.form.addRow("Knoten (optional)", self.knoten)
        # Ampel
        self.ampel = label("", "klein", wort=True)
        self.ampel.setObjectName("tz_ampel")
        self.ampel.setTextFormat(Qt.RichText)
        self.lay.addWidget(self.ampel)
        self._knoepfe("🔊 Zuordnen" if not self.ereignis else "Speichern")
        for sig in (self.ton.currentIndexChanged, self.clip.currentIndexChanged, self.zeit.valueChanged,
                    self.knoten.currentTextChanged):
            sig.connect(lambda *_: self.pruefen_live())
        self.clip.currentIndexChanged.connect(lambda _i: self._zeit_grenze())
        self.art.geaendert.connect(lambda _i: self.pruefen_live())
        self.pruefen_live()

    def _zeit_grenze(self):
        d = (self._info.get("clips") or {}).get(self.clip.currentData())
        self.zeit.setRange(0.0, max(float(d), 0.0) if d else 600.0)

    def werte(self) -> dict:
        arten = [a for a, _t in ART_KNOEPFE]
        kn = self.knoten.currentData() if self.knoten.currentText() == self.knoten.itemText(self.knoten.currentIndex()) \
            else self.knoten.currentText().strip()
        return {"ton": self.ton.currentData(), "clip": self.clip.currentData(), "zeit_s": round(self.zeit.value(), 3),
                "knoten": str(kn or ""), "art": arten[max(0, self.art.index())]}

    def _aufruf(self, nur_pruefen: bool) -> tuple[bool, dict | str]:
        p, b, mo, v = self.fuer
        w = self.werte()
        if not w["ton"]:
            return False, "Noch kein Ton gewählt."
        if not w["clip"]:
            return False, "Dieses Modell hat keinen Clip."
        alt = self.ereignis or {}
        if alt.get("id") and (alt.get("art") == w["art"] and alt.get("clip") == w["clip"]):
            eid = alt["id"]                                          # Ändern: gleiche ID (ersetzt)
        else:
            eid = kern.wert("ton_clip.neue_id", p, b, mo, w["ton"], w["clip"], w["art"], v, standard=None)
        weg = [alt["id"]] if alt.get("id") and alt["id"] != eid and not nur_pruefen else None
        return kern.rufe("ton_clip.ton_an_clip", p, b, mo, v, ton=w["ton"], clip=w["clip"], zeit_s=w["zeit_s"],
                         knoten=w["knoten"], art=w["art"], id=eid, entfernen=weg, nur_pruefen=nur_pruefen)

    def pruefen_live(self):
        self.art_text.setText(ART_ERKLAERUNG[self.werte()["art"]])
        ok, erg = self._aufruf(True)
        if not ok:
            self._ampel("rot", str(erg))
        elif erg.get("fehler"):
            self._ampel("rot", "; ".join(erg["fehler"]))
        elif erg.get("warnungen"):
            self._ampel("gelb", "; ".join(re.sub(r"^Ereignis [^:]+: ", "", w) for w in erg["warnungen"]))
        else:
            self._ampel("gruen", "Passt – Clip, Zeitpunkt und Knoten gibt es im Modell.")

    def _ampel(self, stufe: str, text: str):
        farbe = {"gruen": FARBEN["ok"], "gelb": FARBEN["warn"], "rot": FARBEN["bad"]}[stufe]
        self.ampel_stufe = stufe
        self.ampel.setText(f"<span style='color:{farbe}'>●</span> {html.escape(text)}")

    def _pruefen(self):
        ok, erg = self._aufruf(False)
        if not ok:
            self.melde(str(erg))
            return
        if erg.get("fehler"):
            self.melde("Nicht gespeichert: " + "; ".join(erg["fehler"]))
            return
        self.ergebnis = erg
        self.accept()
