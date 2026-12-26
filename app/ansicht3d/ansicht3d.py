"""Ansicht3D: GLB anzeigen, Darstellungsmodi, Markieren per Raycast.

Python <-> JavaScript über QWebChannel (Objekt „bruecke“). Alles lokal, kein Netz.
Fehlt WebGL (oder three.js), wird stattdessen ein Vorschaubild gezeigt.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from PySide6.QtCore import QFile, QIODevice, QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QStackedLayout, QWidget

WEB = Path(__file__).resolve().parent / "web"


SCHEMA = b"knet"
_MIME = {".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".glb": "model/gltf-binary",
         ".css": "text/css", ".json": "application/json", ".png": "image/png"}


def vorbereiten() -> None:
    """Muss VOR der QApplication laufen: meldet das lokale Schema knet:// an.

    Über knet://app/… werden die Web-Dateien und das aktuelle GLB ausgeliefert
    (fetch() und ES-Module funktionieren auf file:// in Chromium nicht zuverlässig).
    """
    try:
        from PySide6.QtWebEngineCore import QWebEngineUrlScheme
        if QWebEngineUrlScheme.schemeByName(SCHEMA).name():
            return
        sch = QWebEngineUrlScheme(SCHEMA)
        sch.setSyntax(QWebEngineUrlScheme.Syntax.Host)
        sch.setFlags(QWebEngineUrlScheme.Flag.SecureScheme | QWebEngineUrlScheme.Flag.LocalAccessAllowed
                     | QWebEngineUrlScheme.Flag.CorsEnabled | QWebEngineUrlScheme.Flag.FetchApiAllowed)
        QWebEngineUrlScheme.registerScheme(sch)
    except Exception:
        pass


_LIEFERANT = None


def _handler_klasse():
    from PySide6.QtCore import QBuffer, QByteArray
    from PySide6.QtWebEngineCore import QWebEngineUrlRequestJob, QWebEngineUrlSchemeHandler

    class Lieferant(QWebEngineUrlSchemeHandler):
        """Liefert web/… und das aktuell gewählte GLB (/modell.glb)."""

        def __init__(self, parent=None):
            super().__init__(parent)
            self.glb: Path | None = None
            self.glb_vergleich: Path | None = None      # zweite Version im Vergleichsmodus (/vergleich.glb)
            self.zaehler = 0

        def requestStarted(self, job):
            pfad = job.requestUrl().path().lstrip("/") or "index.html"
            datei = None
            if pfad.startswith("modell"):
                datei = self.glb
            elif pfad.startswith("vergleich"):
                datei = self.glb_vergleich
            else:
                kandidat = (WEB / pfad).resolve()
                if WEB.resolve() in kandidat.parents:
                    datei = kandidat
            if datei is None or not Path(datei).is_file():
                job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
                return
            puffer = QBuffer(job)
            puffer.setData(QByteArray(Path(datei).read_bytes()))
            puffer.open(QBuffer.ReadOnly)
            mime = _MIME.get(Path(datei).suffix.lower(), "application/octet-stream")
            job.reply(QByteArray(mime.encode()), puffer)
    return Lieferant


def _bruecke_klasse():
    class Bruecke(QObject):
        sig_bereit = Signal()
        sig_geladen = Signal(int)
        sig_fehler = Signal(str)
        sig_markiert = Signal(str)
        sig_kein_webgl = Signal()
        sig_gewaehlt = Signal(int)
        sig_flaeche = Signal(str)
        sig_bild = Signal(str)
        sig_ansicht = Signal(str)
        sig_vergleich = Signal(int)
        sig_gelenk_wert = Signal(str, float)
        sig_clip = Signal(str)
        sig_abfahren_fertig = Signal()
        sig_zustand = Signal(str)
        sig_ego = Signal(str)

        @Slot()
        def bereit(self): self.sig_bereit.emit()

        @Slot(int)
        def geladen(self, n): self.sig_geladen.emit(n)

        @Slot(str)
        def fehler(self, t): self.sig_fehler.emit(t)

        @Slot(str)
        def markiert(self, t): self.sig_markiert.emit(t)

        @Slot()
        def kein_webgl(self): self.sig_kein_webgl.emit()

        @Slot(str)
        def flaecheGewaehlt(self, t): self.sig_flaeche.emit(t)

        @Slot(int)
        def markierungGewaehlt(self, nr): self.sig_gewaehlt.emit(nr)

        @Slot(str)
        def ansichtGewaehlt(self, name): self.sig_ansicht.emit(name)

        @Slot(int)
        def vergleichGeladen(self, n): self.sig_vergleich.emit(n)

        @Slot(str, float)
        def gelenkWert(self, name, wert): self.sig_gelenk_wert.emit(name, wert)

        @Slot(str)
        def clipStand(self, t): self.sig_clip.emit(t)

        @Slot()
        def abfahrenFertig(self): self.sig_abfahren_fertig.emit()

        @Slot(str)
        def zustandStand(self, t): self.sig_zustand.emit(t)

        @Slot(str)
        def egoStand(self, t): self.sig_ego.emit(t)
    return Bruecke


class Ansicht3D(QWidget):
    """Signale: markiert(punkt, kamera), markierung_gewaehlt(nr), geladen(dreiecke), webgl_status(bool)."""

    markiert = Signal(list, dict)
    markierung_gewaehlt = Signal(int)
    flaeche_gewaehlt = Signal(list)       # [x, y, z] des Klickpunkts im „Fläche wählen“-Modus
    geladen = Signal(int)
    ansicht_gewaehlt = Signal(str)        # Ansichtswürfel/Ansichtsknopf: vorne | hinten | links | rechts | oben | unten | iso | einpassen
    webgl_status = Signal(bool, str)
    vergleich_geladen = Signal(int)       # Vergleichsversion geladen (Dreiecke)
    gelenk_wert = Signal(str, float)      # Bewegung: Gelenkstellung beim Abfahren (Name, Grad bzw. m)
    clip_stand = Signal(dict)             # Bewegung: {name, zeit, dauer, laeuft, tempo}
    abfahren_fertig = Signal()
    zustand_stand = Signal(dict)          # Zustände: {zustand, spielt, laeuft, clips} – z. B. „Abspielen fertig“
    ego_stand = Signal(dict)              # Ego-Kamera im Viewer beendet (Esc, Ansichtswürfel): {aktiv: False, pos, …}

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bereit = False
        self._webgl = None            # None = noch unbekannt
        self._wartend: list[str] = []
        self._glb: Path | None = None
        self._vorschau: Path | None = None
        self._modus = "textur"
        self._markieren = False
        self._waehlen = False
        self._marken: list = []
        self._ansicht = None
        self._kamera_behalten = False
        self._vergleich: dict = {"glb": None, "art": "aus", "teil": 0.5, "namen": ("", "")}
        self._kollision = False
        self._stapel = QStackedLayout(self)
        self._stapel.setContentsMargins(0, 0, 0, 0)
        self._stapel.setStackingMode(QStackedLayout.StackAll)
        self._fallback = QLabel("", self)
        self._fallback.setAlignment(Qt.AlignCenter)
        self._fallback.setObjectName("ansichtFallback")
        self._fallback.setWordWrap(True)
        self._fallback.hide()
        try:
            self._baue_web()
        except Exception as e:  # WebEngine fehlt o. ä.
            self._webgl = False
            self._zeige_fallback(f"3D-Ansicht nicht verfügbar: {e}")
            return
        self._stapel.addWidget(self._fallback)

    # ---------- Aufbau ----------
    def _baue_web(self):
        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self._ansicht = QWebEngineView(self)
        self._ansicht.setContextMenuPolicy(Qt.NoContextMenu)            # kein englisches Browser-Menü; rechte Taste dreht/verschiebt
        self._rechte_taste = "drehen"
        s = self._ansicht.settings()
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, False)
        s.setAttribute(QWebEngineSettings.WebGLEnabled, True)
        s.setAttribute(QWebEngineSettings.Accelerated2dCanvasEnabled, True)
        self._ansicht.page().setBackgroundColor(Qt.transparent)
        profil = self._ansicht.page().profile()
        global _LIEFERANT
        if _LIEFERANT is None:      # ein Lieferant je Prozess (Schema darf nur einmal angemeldet werden)
            _LIEFERANT = _handler_klasse()(QApplication.instance())
            profil.installUrlSchemeHandler(SCHEMA, _LIEFERANT)
        self._lieferant = _LIEFERANT
        self._br = _bruecke_klasse()()
        self._br.sig_bereit.connect(self._js_bereit)
        self._br.sig_geladen.connect(self.geladen)
        self._br.sig_fehler.connect(lambda t: self._zeige_hinweis("Modell konnte nicht geladen werden: " + t))
        self._br.sig_markiert.connect(self._js_markiert)
        self._br.sig_kein_webgl.connect(lambda: self._kein_webgl("WebGL ist auf diesem Rechner nicht verfügbar."))
        self._br.sig_gewaehlt.connect(self.markierung_gewaehlt)
        self._br.sig_flaeche.connect(self._js_flaeche)
        self._br.sig_ansicht.connect(self.ansicht_gewaehlt)
        self._br.sig_vergleich.connect(self.vergleich_geladen)
        self._br.sig_gelenk_wert.connect(self.gelenk_wert)
        self._br.sig_clip.connect(self._js_clip)
        self._br.sig_abfahren_fertig.connect(self.abfahren_fertig)
        self._br.sig_zustand.connect(self._js_zustand)
        self._br.sig_ego.connect(self._js_ego)
        self._kanal = QWebChannel(self._ansicht.page())
        self._kanal.registerObject("bruecke", self._br)
        self._ansicht.page().setWebChannel(self._kanal)
        # qwebchannel.js aus den Qt-Ressourcen einspritzen (file:// darf qrc: nicht laden)
        datei = QFile(":/qtwebchannel/qwebchannel.js")
        if datei.open(QIODevice.ReadOnly):
            skript = QWebEngineScript()
            skript.setName("qwebchannel")
            skript.setSourceCode(bytes(datei.readAll()).decode("utf-8"))
            skript.setInjectionPoint(QWebEngineScript.DocumentCreation)
            skript.setWorldId(QWebEngineScript.MainWorld)
            self._ansicht.page().scripts().insert(skript)
            datei.close()
        self._stapel.addWidget(self._ansicht)
        self._ansicht.load(QUrl("knet://app/index.html"))

    # ---------- JS-Aufrufe ----------
    def _js(self, code: str):
        if self._ansicht is None:
            return
        if not self._bereit:
            self._wartend.append(code)
            return
        self._ansicht.page().runJavaScript(code)

    def _js_bereit(self):
        self._bereit = True
        self._webgl = True
        self.webgl_status.emit(True, "WebGL aktiv")
        self._fallback.hide()
        self._js(f"viewer.rechteTaste({json.dumps(self._rechte_taste)})")
        for c in self._wartend:
            self._ansicht.page().runJavaScript(c)
        self._wartend.clear()
        if self._glb:
            self._js(self._lade_js())

    def _lade_js(self) -> str:
        self._lieferant.glb = self._glb
        self._lieferant.zaehler += 1
        behalten = "true" if self._kamera_behalten else "false"
        return f"viewer.laden('knet://app/modell.glb?v={self._lieferant.zaehler}', {behalten}, {json.dumps(self._ruhe())})"

    def _ruhe(self) -> list[str]:
        """Knotenpfade, die in Ruhe aus sein müssen (Zustandskennzeichen nach dem Regelsatz des Projekts:
        zustaende.ruhe_verbergen). Leer: der Viewer blendet nach seiner eigenen Erkennung aus (Wrack, Gerüst, Betrieb)."""
        if self._glb is None:
            return []
        try:
            from app import kern
            return list(kern.wert("zustaende.ruhe_verbergen", self._glb, standard=[]) or [])
        except Exception:  # noqa: BLE001 – nur eine Hilfe beim Anzeigen
            return []

    def _js_markiert(self, text: str):
        try:
            d = json.loads(text)
        except ValueError:
            return
        self.markiert.emit(d["punkt"], d["kamera"])

    def _js_clip(self, text: str):
        try:
            self.clip_stand.emit(json.loads(text))
        except ValueError:
            pass

    def _js_zustand(self, text: str):
        try:
            self.zustand_stand.emit(json.loads(text))
        except ValueError:
            pass

    def _js_ego(self, text: str):
        try:
            self.ego_stand.emit(json.loads(text))
        except ValueError:
            pass

    def _js_flaeche(self, text: str):
        try:
            self.flaeche_gewaehlt.emit([float(x) for x in json.loads(text)["punkt"]])
        except (ValueError, KeyError, TypeError):
            pass

    def _kein_webgl(self, grund: str):
        self._webgl = False
        self.webgl_status.emit(False, grund)
        self._zeige_fallback(grund)

    # ---------- Öffentliche Methoden ----------
    def laden(self, glb_pfad, vorschau_png=None, kamera_behalten=False):
        """Lädt ein GLB. vorschau_png wird gezeigt, falls WebGL fehlt.
        kamera_behalten: Blickrichtung beibehalten (Versionen vergleichen – Drehungen bleiben sichtbar)."""
        self._kamera_behalten = bool(kamera_behalten)
        self._glb = Path(glb_pfad) if glb_pfad else None
        self._vorschau = Path(vorschau_png) if vorschau_png else None
        if self._webgl is False:
            self._zeige_fallback("WebGL fehlt – Vorschaubild statt 3D.")
            return
        if self._glb is None or not self._glb.exists():
            self._js("viewer.leeren()")
            self._zeige_hinweis("Noch kein Modell in dieser Version.")
            return
        self._fallback.hide()
        if self._bereit:   # sonst lädt _js_bereit() das GLB
            self._js(self._lade_js())
        self.setze_markierungen(self._marken)

    def leeren(self):
        self._glb = None
        self._vergleich.update(glb=None, art="aus")
        self._js("viewer.leeren()")

    def modus(self, name: str):
        """name: textur | draht | ohne_farbe"""
        self._modus = name
        self._js(f"viewer.modus({json.dumps(name)})")

    def markier_modus(self, an: bool):
        self._markieren = bool(an)
        self._js(f"viewer.markieren({'true' if an else 'false'})")

    def waehl_modus(self, an: bool):
        """„Diese Fläche = …“: Klick aufs Modell meldet nur den Punkt (Signal flaeche_gewaehlt), schaltet Markieren aus."""
        self._waehlen = bool(an)
        if an:
            self._markieren = False
        self._js(f"viewer.waehlen({'true' if an else 'false'})")

    def zielpunkt(self, punkt=None):
        """Zeigt einen cyanfarbenen Zielring an dieser Stelle (None entfernt ihn)."""
        self._js(f"viewer.zielpunkt({json.dumps(list(punkt) if punkt else None)})")

    def setze_markierungen(self, marken: list):
        """marken: [{nr, text, punkt:[x,y,z], erledigt}]"""
        self._marken = list(marken or [])
        self._js(f"viewer.setzeMarkierungen({json.dumps(self._marken)})")

    def kamera_setzen(self, pos, ziel):
        self._js(f"viewer.kamera({json.dumps(list(pos))},{json.dumps(list(ziel))})")

    def ansicht_setzen(self, name: str):
        """Ansicht von vorne, hinten, links, rechts, oben, unten oder iso (wie der Ansichtswürfel)."""
        self._js(f"viewer.ansicht({json.dumps(name)})")

    def einpassen(self):
        self._js("viewer.einpassen()")

    def rechte_taste(self, modus: str):
        """„drehen“ oder „verschieben“: Belegung der rechten Maustaste im Viewer."""
        self._rechte_taste = "verschieben" if modus == "verschieben" else "drehen"
        self._js(f"viewer.rechteTaste({json.dumps(self._rechte_taste)})")

    def rts_kamera(self):
        self._js("viewer.rts()")

    def masstab(self, an: bool):
        self._js(f"viewer.masstab({'true' if an else 'false'})")

    # ---------- Versionen vergleichen (zwei Ausschnitte im selben Canvas, eine gemeinsame Kamera) ----------
    def vergleich_laden(self, glb_pfad, name_links: str, name_rechts: str):
        """Lädt eine zweite Version zum Vergleich. Die Kamera bleibt stehen; beide Seiten drehen sich immer gemeinsam."""
        glb = Path(glb_pfad) if glb_pfad else None
        gleich = glb is not None and glb == self._vergleich["glb"] and (name_links, name_rechts) == self._vergleich["namen"]
        self._vergleich.update(glb=glb, namen=(name_links, name_rechts))
        if self._ansicht is None or glb is None or not glb.is_file():
            return False
        if gleich:                    # schon geladen: nicht neu laden (die Kamera bleibt ohnehin stehen)
            return True
        self._lieferant.glb_vergleich = glb
        self._lieferant.zaehler += 1
        self._js(f"viewer.vergleichLaden('knet://app/vergleich.glb?v={self._lieferant.zaehler}', "
                 f"{json.dumps(name_links)}, {json.dumps(name_rechts)})")
        return True

    def vergleich_art(self, art: str):
        """„nebeneinander“, „wischen“ oder „aus“."""
        self._vergleich["art"] = art if art in ("nebeneinander", "wischen") else "aus"
        self._js(f"viewer.vergleichArt({json.dumps(self._vergleich['art'])})")

    def vergleich_teilung(self, anteil: float):
        """Wischregler: 0 … 1, Anteil der linken (gezeigten) Version."""
        self._vergleich["teil"] = max(0.02, min(0.98, float(anteil)))
        self._js(f"viewer.vergleichTeilung({self._vergleich['teil']})")

    def vergleich_beenden(self):
        self._vergleich.update(glb=None, art="aus")
        self._js("viewer.vergleichEntfernen()")

    def vergleich_zustand(self) -> dict:
        return dict(self._vergleich)

    def kollision_zeigen(self, an: bool):
        """Kollisionskörper als Drahtgitter einblenden (sonst unsichtbar)."""
        self._kollision = bool(an)
        self._js(f"viewer.kollisionZeigen({'true' if an else 'false'})")

    # ---------- Bewegung (Gelenke, Clips, Skelett, Durchdringung) ----------
    def bewegung_an(self, gelenke: list[dict]):
        """Gelenke im Viewer anlegen (Liste aus core.dienste.gelenke.lesen) und Drehpunkte/Achsen/Bereiche zeigen."""
        self._js(f"viewer.bewegungAn({json.dumps(gelenke)})")

    def bewegung_aus(self):
        self._js("viewer.bewegungAus && viewer.bewegungAus()")

    def gelenk_setzen(self, name: str, wert: float):
        self._js(f"viewer.gelenkSetzen({json.dumps(name)}, {float(wert)})")

    def gelenk_grenzen(self, name: str, grenzen):
        self._js(f"viewer.gelenkGrenzen({json.dumps(name)}, {json.dumps(list(grenzen) if grenzen else None)})")

    def gelenk_waehlen(self, name: str | None):
        self._js(f"viewer.gelenkWaehlen({json.dumps(name)})")

    def gelenke_zurueck(self):
        self._js("viewer.gelenkeZurueck()")

    def helfer_zeigen(self, an: bool):
        self._js(f"viewer.helferZeigen({'true' if an else 'false'})")

    def abfahren(self, name: str | None, sek: float = 3.0):
        self._js(f"viewer.abfahren({json.dumps(name)}, {float(sek)})")

    def abfahren_stopp(self):
        self._js("viewer.abfahrenStopp()")

    def skelett_zeigen(self, an: bool):
        self._js(f"viewer.skelettZeigen({'true' if an else 'false'})")

    def clip_spielen(self, name: str):
        self._js(f"viewer.clipSpielen({json.dumps(name)})")

    def clip_pause(self, pause: bool):
        self._js(f"viewer.clipPause({'true' if pause else 'false'})")

    def clip_zeit(self, t: float, name: str | None = None):
        """Clip an die Stelle ``t`` (angehalten); mit ``name`` wird dieser Clip dafür erst gewählt."""
        self._js(f"viewer.clipZeit({float(t)}, {json.dumps(name)})")

    def clip_tempo(self, f: float):
        self._js(f"viewer.clipTempo({float(f)})")

    def clip_stopp(self):
        self._js("viewer.clipStopp()")

    def clip_schleife(self, an: bool):
        """Clip in Schleife (an) oder einmal abspielen und am Ende stehen bleiben – gilt für Prüfstand und Clip-Leiste."""
        self._js(f"viewer.clipSchleife && viewer.clipSchleife({'true' if an else 'false'})")

    def clip_beenden_in(self, spec: dict | None):
        """Clip beenden und das Modell in einem Zustand stehen lassen (ohne sichtbaren Sprung: beides im selben Bild)."""
        self._js(f"viewer.clipStopp(); viewer.zustand && viewer.zustand({json.dumps(spec)}, false)")

    def zustand_anteil(self, spec: dict | None, k: float):
        """Zwischenstellung zwischen Ruhe (0) und Zustand ``spec`` (1) – für Gelenk-Zustände ohne Clip."""
        self._js(f"viewer.zustandAnteil && viewer.zustandAnteil({json.dumps(spec)}, {float(k):.4f})")

    # ---------- Zustände (Ruhe, ausgefahren …; siehe core/dienste/zustaende.py) ----------
    def zustaende_definieren(self, gelenke: list[dict] | None, zustaende: list[dict] | None = None):
        """Gelenk-Definitionen (zustaende.ermitteln()["gelenke"]) und alle Zustände des Modells (ohne Ruhe; die Kamera
        passt sich beim Laden an die Hülle über alle an, damit sie beim Umschalten stehen bleiben kann)."""
        z = [x for x in (zustaende or []) if x.get("art") != "ruhe"]
        self._js(f"viewer.zustandDefinieren && viewer.zustandDefinieren({json.dumps(list(gelenke or []))}, {json.dumps(z)})")

    def zustand_setzen(self, spec: dict | None, weich: bool = True):
        """Modell (beide Seiten im Vergleich) in einen Zustand stellen; None = Ruhe. Die Kamera bleibt, wo sie ist."""
        self._js(f"viewer.zustand && viewer.zustand({json.dumps(spec)}, {'true' if weich else 'false'})")

    def zustand_abspielen(self, spec: dict | None, clip: str | None = None):
        """Einen Clip einmal abspielen (ohne Angabe: den des Zustands) und danach im gewählten Zustand stehen bleiben."""
        self._js(f"viewer.zustandAbspielen && viewer.zustandAbspielen({json.dumps(spec)}, {json.dumps(clip)})")

    def zustand_stopp(self):
        self._js("viewer.zustandStopp && viewer.zustandStopp()")

    def zustand_bild(self, spec: dict | None, ziel: Path, fertig=None, px: int = 512) -> bool:
        """Quadratisches Bild der gezeigten Version im Zustand ``spec`` speichern (unsichtbar, Kamera bleibt)."""
        if self._ansicht is None or not self._bereit:
            return False

        def rueck(daten):
            if not daten or "," not in daten:
                if fertig:
                    fertig(None)
                return
            Path(ziel).parent.mkdir(parents=True, exist_ok=True)
            Path(ziel).write_bytes(base64.b64decode(daten.split(",", 1)[1]))
            if fertig:
                fertig(Path(ziel))
        self._ansicht.page().runJavaScript(f"viewer.zustandBild ? viewer.zustandBild({json.dumps(spec)}, {int(px)}) : ''", rueck)
        return True

    # ---------- Prüfstand (Schadenszustände, Kollisionsboxen, Bruchstücke; siehe core/dienste/pruefstand.py) ----------
    def schaden_setzen(self, zustand: str | None, plan: dict | None = None):
        """Schadenszustand zeigen (intakt, beschaedigt, …): blendet die Zustandsknoten um. Objekte ohne ihn bleiben intakt.
        ``plan`` {zeigen, verbergen} (Knotenpfade) schaltet zusätzlich Zustände über extras/Knotennamen um."""
        self._js(f"viewer.schadenSetzen && viewer.schadenSetzen({json.dumps(zustand or 'intakt')}, {json.dumps(plan)})")

    # ---------- Ego-Kamera (Augenhöhe 1,7 m; siehe web/ego.js) ----------
    def ego(self, an: bool):
        """Ego-Kamera an (Start dort, wohin die Ansicht schaut; sonst vor dem Modell) bzw. zurück zur Orbit-Kamera."""
        self._js("viewer.egoStart && viewer.egoStart()" if an else "viewer.egoStopp && viewer.egoStopp()")
        if an and self._ansicht is not None:
            self._ansicht.setFocus(Qt.OtherFocusReason)     # Tasten (WASD, Pfeile, Esc) gehen an die Ansicht

    def dach_ausblenden(self, an: bool):
        """Ego-Kamera: Dach-Knoten (Roof …) aus- bzw. wieder einblenden. Beim Verlassen der Ego-Kamera kommt das Dach zurück."""
        self._js(f"viewer.dachAusblenden && viewer.dachAusblenden({'true' if an else 'false'})")

    def ego_kollision(self, an: bool):
        """Ego-Kamera: Kollision an (Zylinder 0,3 × 1,8 m, Schwerkraft, Stufen bis 0,35 m) bzw. freies Fliegen (wie Taste C)."""
        self._js(f"viewer.egoKollision && viewer.egoKollision({'true' if an else 'false'})")
        if self._ansicht is not None:
            self._ansicht.setFocus(Qt.OtherFocusReason)

    def pruefkoerper(self, daten: dict | None):
        """EG2: Prüfkörper aus den Beilagen (core/dienste/pruefkoerper.lesen) – Vorrang vor Kollisionsknoten und
        sichtbarer Form beim Begehen; „Kollision zeigen“ bzw. Taste K zeigt sie. None = keine."""
        self._js(f"viewer.egoPruefkoerper && viewer.egoPruefkoerper({json.dumps(daten)})")

    def ego_setzen(self, pos, ziel):
        """Ego-Kamera an eine Augenposition mit Blick auf ``ziel`` (z. B. aus einer Markierung)."""
        self._js(f"viewer.egoSetzen && viewer.egoSetzen({json.dumps(list(pos))},{json.dumps(list(ziel))})")
        if self._ansicht is not None:
            self._ansicht.setFocus(Qt.OtherFocusReason)

    def kollisions_boxen(self, boxen: list | None):
        """Kollisionsboxen aus beilagen/zustaende.json als gelbes Drahtgitter (lokale Modellmeter); leer = aus."""
        self._js(f"viewer.kollisionsBoxen && viewer.kollisionsBoxen({json.dumps(list(boxen or []))})")

    def grundriss_linien(self, linien: list | None):
        """Grundriss-Overlay: Linienzüge aus grundriss.overlay_linien (Modellmeter) über das Modell zeichnen; leer = aus."""
        self._js(f"viewer.grundrissLinien && viewer.grundrissLinien({json.dumps(list(linien or []))})")

    def bruch_farbig(self, an: bool):
        """Bruchstücke (extras.bruchstueck) je Stück in einer eigenen Farbe absetzen."""
        self._js(f"viewer.bruchFarbig && viewer.bruchFarbig({'true' if an else 'false'})")

    def teile_markieren(self, namen: list[str], punkte: list | None = None):
        """Teile rot einfärben und Berührstellen als rote Punkte zeigen (leere Liste = aufheben)."""
        self._js(f"viewer.teileMarkieren({json.dumps(list(namen or []))}, {json.dumps(list(punkte or []))})")

    def js_wert(self, code: str, rueck):
        """Wertet einen JS-Ausdruck aus (für Tests und Diagnose); rueck(wert) kommt asynchron."""
        if self._ansicht is None or not self._bereit:
            return False
        self._ansicht.page().runJavaScript(code, rueck)
        return True

    def bild_speichern(self, ziel: Path, fertig=None):
        """Speichert den aktuellen Bildausschnitt als PNG."""
        if self._ansicht is None or not self._bereit:
            return False

        def rueck(daten):
            if not daten or "," not in daten:
                return
            Path(ziel).write_bytes(base64.b64decode(daten.split(",", 1)[1]))
            if fertig:
                fertig(Path(ziel))
        self._ansicht.page().runJavaScript("viewer.bild()", rueck)
        return True

    def hat_webgl(self):
        return self._webgl

    def view(self):
        return self._ansicht

    # ---------- Fallback ----------
    def _zeige_hinweis(self, text: str):
        self._fallback.setPixmap(QPixmap())
        self._fallback.setText(text)
        self._fallback.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._fallback.show()
        self._fallback.raise_()

    def _zeige_fallback(self, text: str):
        if self._vorschau and self._vorschau.exists():
            pm = QPixmap(str(self._vorschau))
            self._fallback.setText("")
            self._fallback.setPixmap(pm.scaled(self.size() * 0.9, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self._fallback.setPixmap(QPixmap())
            self._fallback.setText(text)
        self._fallback.show()
        self._fallback.raise_()
