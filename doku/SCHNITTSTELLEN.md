# Knet-O-MatI – Schnittstellen für den Prototyp 1 (verbindlich für alle Worker)

Stand 19.12.2026. Diese Datei ist der Vertrag zwischen den Workern. Wenn du eine Signatur ändern musst,
schreib es in deinen Abschlussbericht und halte die alte Form am Leben (Alias), statt sie still zu ändern.

## 0. Rahmen

- Python 3.13. Umgebung: `"$KIW"/venv-app/bin/python`, nach `source ".../werkstatt/env.sh"`.
  Pfade enthalten **Leerzeichen**: immer quoten.
- Repo-Wurzel `programm/` (= PROG). Start: `python main.py`. Tests: `python -m pytest -q tests`.
- Pakete vorhanden: PySide6 6.12 (mit QtWebEngine), Pillow, numpy, faster-whisper, sounddevice, pytest.
  **Nichts weiter installieren.** Wenn etwas fehlt: im Bericht melden.
- Sprache: Oberfläche, Meldungen, Kommentare, Docstrings auf **Deutsch**. Bezeichner deutsch oder englisch, aber einheitlich je Modul.
- Leitfarbe Orange `#e8833a`, dunkles Theme (Werte siehe `planung/entwurf/oberflaeche.html`, `:root`).
- Logo/Titel: „**K**net-O-Mat**I**“, K und I orange.
- `core/` importiert **nie** PySide6. Langlaufendes (ComfyUI, Blender, Whisper) nie im GUI-Thread.
- Keine Netzwerkzugriffe außer `127.0.0.1` (ComfyUI). Keine Telemetrie.
- Vorlage für Muster und Stil: Cut-O-Mat unter `~/Claudeprojekte/cut-o-mat/cut-o-mat-app/` (nur lesen, Code darf kopiert/angepasst werden, er gehört Timo).

## 1. Pfade und Einstellungen – `core/pfade.py` (W1)

```python
def werkstatt() -> Path        # Env KNETOMATI_WERKSTATT, sonst Env KIW, sonst ~/.local/share/knetomati
def daten() -> Path            # werkstatt()/"daten"
def projekte_dir() -> Path     # daten()/"projekte"
def feedback_dir() -> Path     # daten()/"feedback"
def jobs_dir() -> Path         # daten()/"jobs"
def comfyui_dir() -> Path      # werkstatt()/"comfyui"
def blender_bin() -> str       # Env KNETOMATI_BLENDER, sonst shutil.which("blender"), sonst ""
```
Tests setzen `KNETOMATI_WERKSTATT` auf ein tmp-Verzeichnis (Pflicht: echte Daten nie anfassen).

## 2. Datenmodell auf der Platte (W1)

```
projekte/<projekt_id>/
  projekt.toml                  # [projekt] name, engine ("godot"|"web"|"unreal"|"dateien"), spielordner (nur lesen, optional)
                                # [einheiten] laenge="m", oben="+Y"   [budgets] <bereich> = max_dreiecke
  eingang/
  bereiche/<bereich_id>/<modell_id>/
    modell.md                   # Kopf als YAML-artige Zeilen "schluessel: wert", dann freier Text
    modell.json                 # {"id","name","bereich","status","masse":[...],"erstellt"}
    quellen/<datei> + quellen/quellen.json   # [{datei, art, einheit, herkunft, lizenz, sha256, original, importiert}]
    versionen/v<n>/
      modell.glb
      manifest.json             # siehe unten
      bericht.md
      markierungen.json         # [{nr, text, punkt:[x,y,z], kamera:{pos:[..], ziel:[..]}, erledigt:false,
                                #   pose?: {id, name, art, clip?, stelle?, zeit?, gelenke?, quelle?}}]  (pose fehlt = Ruhe)
                                #   aus dem Prüfstand zusätzlich: zustand? (Schadenszustand, fehlt = intakt),
                                #   pose.quelle = "pruefstand", bild? ("markierungen/wunsch_….png", relativ zur Version)
                                #   kamera.ego = true: in der Ego-Kamera gesetzt (pos = Auge, 1,7 m über dem Boden)
      markierungen/*.png        # Bildausschnitte der Prüfstand-Wünsche
      beilagen/zustaende.json   # Schadenszustände (Format: planung schadenszustaende_format.md), Kollisionsboxen
      vorschau/*.png
      wunschbilder/m<nr>.png    # Blick auf die Stelle beim Markieren (3D-Ansicht), geht beim Nachbessern in den Chat
  auftraege/<YYYY-MM-DD>_<auftrag_id>/
    auftrag.md                  # menschlich lesbar, Abschnitte "## Was", "## Maße", "## Vorgaben", "## Lieferung"
    auftrag.json                # maschinenlesbar, Quelle der Wahrheit für Status
    anhaenge/
  lieferungen/<modell_id>_v<n>/ # eingefroren: modell.glb, manifest.json, bericht.md, vorschau/, pruefsummen.sha256
  lieferungen/<modell_id>_v<n>.zip # Lieferpaket: derselbe Inhalt + paket.json (core/dienste/pakete.py)
  wissen/
  CREDITS.md
  chat.jsonl                    # Werkstatt-Chat: eine Nachricht je Zeile, nur anhängen (Sperre chat.jsonl.lock),
                                # siehe core/dienste/chat.py und doku/MCP.md „Werkstatt-Chat“
  chat_bilder/  chat_gelesen.json  chat_uebernahme.json
daten/chat/chat.jsonl           # allgemeiner Chat ohne Projekt (gleicher Aufbau)
daten/ki_sitzungen/pid_<pid>.json   # Herzschlag der MCP-Sitzungen {name, art, pid, zuletzt, modellbau, wartet}
```
IDs: klein, `a-z0-9_`, aus Namen erzeugt (`slug()`), Umlaute → ae/oe/ue/ss.
Schreiben immer atomar (tmp-Datei + `os.replace`).

### auftrag.json
```json
{"id":"solarfeld","titel":"Solarfeld","projekt":"mein_spiel","bereich":"gebaeude","modell":"solarfeld",
 "status":"eingang|freigegeben|in_arbeit|abnahme|bereitgestellt|zurueck|verworfen|zusammengefuehrt",
 "weg":"ki|skript|hand|fremd","absender":"timo|<session>","erstellt":"ISO","nacht":false,
 "masse":[{"was":"hoehe|laenge|breite|tiefe|grundriss","wert":8.0,"wert2":null,"einheit":"m|cm|mm","art":"genau|hoechstens|mindestens|bereich"}],
 "max_dreiecke":8000,"beschreibung":"…","anhaenge":["skizze.png"]}
```
Status `zusammengefuehrt` (mit Feld `"zusammengefuehrt_in":"<id>"`): Der Auftrag lebt in einem neueren Auftrag desselben
Modells weiter, z. B. wenn eine Abnahme zurückgenommen wird, während schon ein Folgeauftrag offen ist. Er zählt nicht als
offen (`auftraege.OFFEN` = eingang, freigegeben, in_arbeit, zurueck, abnahme). Pro Modell ist höchstens ein offener
Auftrag führend: `auftraege.fuehrender()` (der neueste offene). Verlaufseinträge mit `"hinweis":true` sind Notizen ohne
Statuswechsel (`auftraege.hinweis_anhaengen()`); gleicher Status + gleicher Text innerhalb von 5 Minuten wird nicht doppelt
eingetragen.
`auftrag.md` wird aus dem JSON erzeugt (und umgekehrt: Wenn ein Mensch/KI nur eine .md mit Kopfzeilen ablegt, liest
`auftraege.einlesen()` sie und erzeugt das JSON).

### manifest.json (Version)
```json
{"modell":"wikinger_axt","version":1,"quelle":"ki|skript|hand|fremd","erstellt":"ISO",
 "eingaben":["quellen/axt.png"],"parameter":{"aufloesung":1024,"seed":42},
 "dreiecke":8000,"masse_m":[0.15,0.90,0.88],"materialien":["Material_0"],
 "lizenz":{"art":"eigen","hinweise":["DINOv3-Lizenz (Meta) für Erzeugung genutzt"]},
 "dateien":{"modell.glb":"<sha256>"},"status":"neu|abnahme|abgenommen|zurueck"}
```

## 3. Kern-Dienste – `core/dienste/*.py` (W1), reine Funktionen/Klassen ohne GUI

```python
# projekte.py
liste() -> list[dict]                                   # [{id,name,engine}]
anlegen(name, engine, spielordner=None) -> dict
lade(projekt_id) -> dict                                # projekt.toml als dict
baum(projekt_id) -> dict                                # {bereiche:[{id,name,modelle:[{id,name,status,versionen:[n…]}]}]}
bereich_anlegen(projekt_id, name) -> str
modell_anlegen(projekt_id, bereich_id, name) -> str
modell_pfad(projekt_id, bereich_id, modell_id) -> Path
neue_version(projekt_id, bereich_id, modell_id) -> tuple[int, Path]   # legt versionen/v<n>/ an
version_pfad(projekt_id, bereich_id, modell_id, n) -> Path

# auftraege.py
liste(projekt_id, status=None) -> list[dict]
anlegen(projekt_id, daten: dict) -> dict                # schreibt json+md, status "eingang"
lade(projekt_id, auftrag_id) -> dict
markdown(projekt_id, auftrag_id) -> str
status_setzen(projekt_id, auftrag_id, status, notiz="") -> dict
einlesen(projekt_id) -> int                             # fremd abgelegte .md übernehmen

# import_dateien.py
ART = ["referenz","ki_eingabe","vorlage","rohform","textur","fremd_asset"]
vorschlag(pfad) -> dict                                 # {art, einheit, hinweis} nach Dateiendung (STL → einheit "mm", Hinweis)
importieren(projekt_id, bereich_id, modell_id, pfad, art, einheit=None, herkunft="eigen", lizenz="eigen") -> dict
                                                        # KOPIERT nach quellen/, sha256, quellen.json; Original bleibt

# bestand.py
scannen(projekt_id) -> list[dict]                       # GLB im spielordner (nur lesen): {pfad, groesse}
uebernehmen(projekt_id, bereich_id, pfad) -> dict       # kopiert als neues Modell, Version v0, status "uebernommen"

# versionen.py
manifest_schreiben(version_dir, daten, *, ueberschreiben=False, grund="") ; manifest_lesen(version_dir) -> dict
#   VS1: letzter Ablageschritt; danach sind die Datendateien schreibgeschützt (chmod a-w: *.glb, teile.json,
#   materialzuordnung.json, vorschau/, beilagen/, teile/, texturen/). Ein zweites, neues Manifest → VersionGeschuetzt
#   (PermissionError); Fortschreiben desselben Manifests (gleiches erstellt/version) und manifest_aendern bleiben erlaubt.
#   ueberschreiben=True nur mit Sicherung im Papierkorb (Art "sicherung"), nie bei status "abgenommen".
# versionsschutz.py: ersetzen_vorbereiten(vd, grund) (Sicherung, Schutz weg, Manifest weg – eigene, nicht abgenommene
#   Version neu befüllen); nachtrag(*dateien) (Kontext: Beilage/Draufsicht nachträglich schreiben, Prüfsumme nachziehen);
#   pruefen(vd) -> [Probleme] (Prüfliste „Version vollständig“); nur_unfertige_entfernen(vd); schuetzen/freigeben(vd)
markierungen_lesen(version_dir) -> list ; markierung_hinzu(version_dir, text, punkt, kamera, arten=None, pose=None,
                                                             zustand=None, bild=None) -> dict
# pruefstand.py: schaden_lesen(glb) -> {zustaende: [{name, dreiecke{lod0,lod1?,lod2?}, huelle, hoehe_max, unterkante,
#   grundflaeche, bruchstuecke, kollision, pruefung: [{ok, text}], ok, plan?, art?}], objekte, beilage,
#   extras_zustaende, …}; pose_aus_stand, pose_text
#   Zustände auch über extras/Knotennamen (sonder_zustaende(j)): damage_only (+ replaces) bzw. „Zerstoert“/„Destroyed“
#   → zerstoert, „Damage“ → beschaedigt (zusätzlich), phase_id/„Phase_<id>“ → phase_<id> (mit build_only/„Geruest“),
#   state_only + state → eigener Betriebszustand. Je Zustand plan = {zeigen, verbergen} (Knotenpfade), Dreiecke je
#   sichtbarem Zustand. Vorrang haben SC1s Schnittstellen: zustaende.schaden_zustaende (Chips mit zustand/zeigen/
#   verbergen) und – hat das Projekt einen Regelsatz [konventionen.zustaende] – zustaende.kennzeichen_zustaende samt
#   Grundzustand aus zustaende.ruhe_verbergen (plan_herkunft "kennzeichen", Namen und Dreiecke wie SC1). Die eigene
#   Erkennung ist nur der Rückfall ohne Regelsatz. Schadenszustände gibt es nur im Prüfstand, nicht als Chips der
#   allgemeinen Zustandsleiste (zustaende.ermitteln ohne mit_schaden).
#   Viewer in Ruhe: Ansicht3D übergibt zustaende.ruhe_verbergen an viewer.laden(url, behalten, ruhe); leer = eigene Erkennung.
#   Eigene Zustandsnamen im Format (z. B. aus/aktiv): der sichtbare Basisknoten ist der Grundzustand.
# Viewer (app/ansicht3d/web): pruefstand.js schadenSetzen(z, plan) · ego.js egoStart/egoStopp/egoSetzen(pos, ziel)/
#   egoInfo – Ego-Kamera 1,7 m, WASD/Pfeile 1,5 m/s (Umschalt ×3), Esc zurück; Python: Ansicht3D.ego(an), ego_setzen
#   Kollision (EG1, kollision.js): Zylinder r 0,3 m / 1,8 m, Gleiten, Schwerkraft, Stufen ≤ 0,35 m, kein Boden = y 0;
#   an Kollisionskörpern (-colonly/-convcolonly/_Kollision, nur sichtbarer Zustand), sonst an der sichtbaren Form (Glas
#   = Wand, nie Boden). egoKollision(an) bzw. Taste C = freies Fliegen (E/Q hoch/runter), Taste K = Kollisionskörper
#   zeigen; egoInfo.quelle koerper|sichtbar|frei, egoInfo.luecken {durch, haengen, orte}; Python: Ansicht3D.ego_kollision
#   EG2 Prüfkörper aus den Beilagen (Vorrang vor GLB-Kollisionsknoten und sichtbarer Form): core/dienste/pruefkoerper.lesen
#   (vd, zustand) -> {quelle beilage|grundriss|None, boxen [{mitte, groesse, drehung_y, knoten?}], fluegel [{knoten}],
#   boeden [{boden_y, polygon}], text}; zustaende.json-Boxen je Zustand, sonst Wandboxen aus grundriss.json (Türen/Tore/
#   Durchgänge frei, Fenster zu, Flügel aus den Netzen von oeffnung.knoten). Ansicht3D.pruefkoerper(daten) →
#   viewer.egoPruefkoerper; Boxen mit knoten folgen dem Knoten (Ruhestellung → aktuelle Lage); egoAnzeigeInfo für Tests.
#   EG3 Höhe: pruefkoerper.lesen liefert zusätzlich treppen [{id, von, nach, breite, marker?}], leitern [{id, unten, oben,
#   achse, halte, marker?}] (aus ladders art treppe|leiter, auch ohne quelle) und schwellen (Türschwellen als Boden).
#   Treppen = begehbare Rampen (Marker-Knoten im GLB vorrangig); Boxen, über die eine Treppe führt, gelten auf ihr nicht
#   (egoInfo.pruefkoerper.treppeDurchBox). Leiter: W/E davor = klettern, oben Q = hinunter, A/D = absteigen
#   (egoInfo.klettert, leiterNah). Leertaste = Sprung 0,5 m (vy, amBoden), Taste F = Tür mit extras.knetomati.beweglich
#   scharnier auf/zu (egoTuer, tuerenOffen; beim Verlassen zu). Boden unter den Füßen: Mitte + Ring 0,2 m (steile Stufen).
#   egoAufstiege() → Rampen/Leitern in Weltkoordinaten.
# Zustand „fensterbruch“: Knoten mit extras.knetomati.ersetzt (z. B. Glass_Broken ersetzt Glass) – pruefstand.sonder_zustaende
# Prüfstand-Overlays: PruefstandPanel.overlay_hinzu(widget) (Abschnitt „Ansicht und Overlays“, z. B. Grundriss)
#   „Grundriss zeigen“ (nur mit beilagen/grundriss.json): grundriss.overlay_der_version(vd) -> {linien, ok, fehler}
#   (overlay_linien mit Prüfergebnis, Fehler rot) → Ansicht3D.grundriss_linien(linien) → viewer.grundrissLinien
#   (LineLoops über dem Modell, ohne Tiefentest), viewer.grundrissInfo() -> {linien, rot, arten}
# gelenke.py: lesen(glb, aus_clips=True) – auch Sockel mit extras yaw_/pitch_min_deg/max_deg und Teile, die nur in
#   Clips bewegt werden (Achse und Bereich aus den Clips, grenzen_quelle "clip")
# zustaende.py: ermitteln(glb) -> {zustaende, gelenke, haupt, clips, clip_ende} (Ruhe + markante Stellung je Clip bzw.
#   Gelenk; GLB-extras `zustaende` ersetzen die Automatik), posiertes_glb(glb, zustand, ziel), vorschau_bilder(version_dir)
pruefliste(projekt_id, auftrag_or_None, version_dir) -> list[dict]   # [{punkt, ok:bool|None, text}]
                                                        # prüft: GLB vorhanden, Dreiecke ≤ Budget, Maße laut Auftrag (Toleranz 2 %), Lizenz gesetzt

# lieferung.py
bereitstellen(projekt_id, bereich_id, modell_id, n) -> Path   # nur wenn manifest.status == "abgenommen"
liste(projekt_id) -> list[dict]

# feedback.py (lokal, Vorbild Cut-O-Mat core/services/feedback.py, aber OHNE Cloud: Ordner feedback_dir())
senden(art, text, screenshot_png: bytes|None, protokoll: str) -> str   # legt feedback/<zeit>_<id>/ an (text.md, meta.json, bild.png)
liste(status=None) -> list[dict] ; holen(id) -> dict ; status_setzen(id, status, antwort="")

# glb.py (stdlib, kein Blender nötig)
info(pfad) -> dict      # {dreiecke, vertices, materialien:[..], bbox_min, bbox_max, masse:[x,y,z]} aus GLB-JSON/Accessoren
```

## 4. Motoren – `core/motoren/*.py` und `werkzeuge/blender/*.py` (W2)

```python
# gpu.py
status() -> dict        # {belegt_mb, gesamt_mb, prozesse:[{pid,name,mb}], frei:bool}  via nvidia-smi; ohne GPU: {"verfuegbar":False}

# comfyui.py
class ComfyUI:
    def __init__(self, werkstatt: Path, port=8188)
    def starten(self, timeout=120) -> None              # Popen, eigene Prozessgruppe, Log werkstatt/logs/comfyui.log, wartet auf /system_stats
    def laeuft(self) -> bool
    def stoppen(self) -> None
    def freigeben(self) -> None                         # POST /free unload_models+free_memory
    def bild_zu_3d(self, bild: Path, ziel_glb: Path, aufloesung=1024, seed=42, dreiecke=300000,
                   fortschritt=None, abbrechen=None) -> dict   # Graph wie werkstatt/skripte/testlauf.py (mit Remesh);
                                                        # fortschritt(text:str, anteil:float); Ergebnis {dauer_s, vram_spitze_mb, datei}
    def freistellen(self, bild: Path, ziel_png: Path) -> Path   # BiRefNet → PNG mit Alpha

# blender.py
def ausfuehren(skript: str, *args, timeout=600) -> dict      # blender -b --python werkzeuge/blender/<skript> -- args; liest letzte Zeile "ERGEBNIS {json}"
def vorschau(glb, ziel_prefix, winkel=(30,150)) -> list[Path]
def reduzieren(glb_ein, glb_aus, ziel_dreiecke) -> dict
def anpassen(glb_ein, glb_aus, masse: list[dict], oben="+Y", einheit="m") -> dict   # skalieren nach Auftrags-Maßen, Ursprung unten mittig
def messen(glb) -> dict

# diktat.py
class Diktat:   # faster-whisper "small", CPU int8, Sprache de; Modell lädt beim ersten Gebrauch nach HF_HOME
    def start(self) -> None ; def stop(self) -> str      # Aufnahme über sounddevice 16 kHz mono
    def verfuegbar(self) -> tuple[bool, str]

# warteschlange.py  (Thread-basiert, ohne Qt; GUI verbindet per Callback → queued Signal)
class Warteschlange:
    def __init__(self, werkstatt: Path, beobachter=None)  # beobachter(ereignis: dict)
    def einreihen(self, art: str, daten: dict) -> str     # art: "kneten"|"reduzieren"|"anpassen"|"vorschau"; schreibt jobs/<id>.json
    def liste(self) -> list[dict] ; def abbrechen(self, job_id)
    # "kneten": daten={projekt,bereich,modell,bild,aufloesung,max_dreiecke,masse}
    #   → neue_version → bild_zu_3d → anpassen (Maße) → reduzieren → vorschau → manifest (status "abnahme") → Auftrag status "abnahme"
    # GPU-Schutz: vor KI-Job gpu.status(); fremde Prozesse > 2 GB → Job wartet mit Meldung statt zu starten
```
Blender-Skripte drucken als letzte Zeile `ERGEBNIS {json}`. Remesh/Decimate-Erkenntnisse: siehe `planung/technik/phase0_ergebnis.md`.

## 5. Oberfläche – `app/` (W3)

- `main.py` (PROG-Wurzel): QApplication, Theme, `app.hauptfenster.Hauptfenster`; Option `--offscreen-test` (Fenster bauen, alle Ansichten einmal zeigen, Screenshot je Ansicht nach `/tmp/knetomati_<ansicht>.png`, beenden).
- Aufbau exakt wie Entwurf `planung/entwurf/oberflaeche.html`: Kopfzeile, linke Leiste (Aufträge, Werkstatt, 3D-Ansicht, Abnahme, Projekt & Dateien, Bibliothek, Wissen, Chat, unten ⚙ Einstellungen), Chat-Leiste rechts in Werkstatt/3D/Entscheiden, Projektbaum, Fußzeile Warteschlange.
- `app/ui/diktat_knopf.py`: `DiktatKnopf(ziel_widget)` 🎤 neben jedem Textfeld; nutzt `core.motoren.diktat` im Thread; fehlt Mikrofon → Tooltip, kein Absturz.
- `app/ansicht3d/`: `Ansicht3D(QWidget)` mit QWebEngineView, lädt `web/index.html` (three.js lokal, keine CDN), Methoden `laden(glb_pfad)`, `modus(textur|draht|ohne_farbe)`, Markier-Modus: Klick auf Modell → Raycast → Signal `markiert(punkt, kamera)`; vorhandene Markierungen anzeigen. Fallback wenn WebGL fehlt: Vorschau-PNG anzeigen.
- Import-Dialog, Neuer-Auftrag-Dialog (mit Maßen), Feedback-Dialog (Screenshot des Fensters per `grab()`), Abnahme mit Prüfliste und Knöpfen (Abnehmen nur in der GUI).
- Werkstatt-Bildbearbeitung im Prototyp: anzeigen, zuschneiden, drehen/spiegeln, freistellen (über ComfyUI, falls läuft), Markierung mit Text. Mehr später.

## 6. MCP-Server – `mcp_server.py` (W1)

stdio JSON-RPC wie Cut-O-Mat `mcp_server.py` (eigene Umsetzung, kein mcp-Paket). Werkzeuge im Prototyp:
`projekte`, `projekt_baum`, `auftraege`, `auftrag_anlegen`, `auftrag_lesen`, `modell_info`, `lieferungen`, `feedback_liste`, `feedback_holen`, `feedback_status`.
Kein Werkzeug zum Abnehmen. Schreibt nur über `core/dienste`.

## 7. Arbeitsregeln für alle Worker

- Nur in deinen eigenen Ordnern schreiben (siehe Auftrag). Fremde Dateien lesen ist ok.
- Kein `git commit`, kein `git push`, keine Installation, kein sudo, keine Änderungen außerhalb `programm/` (Ausnahme W2: darf ComfyUI starten/stoppen und `werkstatt/daten/_test/` beschreiben).
- Tests mit `KNETOMATI_WERKSTATT=<tmp>`; echte Projekte unter `werkstatt/daten/projekte` nie verändern.
- Am Ende: kurzer Bericht (was gebaut, wie getestet mit Ausgabe, was offen, Abweichungen von dieser Datei).

## 8. Ton kneten (AU1) – `core/dienste/ton.py`, `app/ui/ton/`

```
projekte/<id>/ton/zeilen.json                       # Aufnahmeliste [{line_id, rolle, sprache, text, untertitel, ton?}]
projekte/<id>/ton/<bereich>/<ton_id>/ton.json       # {id, name, bereich, art sfx|stimme|musik|ambiente, klasse, status, …}
  quellen/  versionen/v<n>/{ton.wav (48 kHz/24 bit), manifest.json, markierungen.json, vorschau/wellenform.png}
lieferungen/ton_<id>_v<n>/  (+ .zip über pakete.py)  # Tondatei am Pfad aus [ton.pfade], manifest.json, pruefsummen.sha256
```
Profil `projekt.toml [ton]`: `abtastrate`, `true_peak_max`, `[ton.lautheit] <klasse> = LUFS`,
`[ton.lieferung.<art>] format (ogg|wav|flac), abtastrate, kanaele (0 = wie Quelle), qualitaet, bits`,
`[ton.pfade] <klasse|art> = "…/{gruppe}/{id}_{aktion}_{nr}.{endung}"` (Platzhalter siehe `ton.lieferpfad`).
Aufträge: `auftrag.json` optional `"ziel": "ton"`, `modell` = `"ton:<id>"`. Chat-Bezug ebenso.
Pakete: `paket.json` hat bei Ton-Lieferungen einen Block `ton` (art, klasse, datei, messung …); Pflichtteil ist die
Tondatei statt `modell.glb`. 3D-Beilage `beilagen/ton.json` format 1: `ton.beilage_pruefen/beilage_schreiben`.
Hauptfenster: `welt` ("3d"|"ton", gemerkt), `welt_setzen(welt)`, `ton_oeffnen(id, version)`.

## 9. Stimmen (AU2) – `core/dienste/stimmen.py`, `app/ui/ton/stimmen.py`, `werkzeuge/stimmen/qwen_sprechen.py`

Zielstimmen für Stimmumwandlung (Seed-VC) und Sprachausgabe (Qwen3-TTS VoiceDesign). Beide laufen **nur als eigene
Prozesse** in ihrer eigenen venv (Seed-VC ist GPL-3.0 und wird nie in die App importiert), mit `HF_HUB_OFFLINE=1`.
```
projekte/<id>/ton/stimmen/<sid>/{stimme.json, referenz.wav}   # Projektstimme, Verweis „<sid>“
<werkstatt>/daten/stimmen/<sid>/{stimme.json, referenz.wav}    # globale Stimme, Verweis „global:<sid>“
<werkstatt>/daten/ton_werkzeuge.json                           # {seedvc, qwentts, qwen_modell, deep_filter, entrauschen}
<werkstatt>/logs/stimmen.log                                   # Ausgabe der Unterprozesse
```
`stimme.json`: `{id, name, art person|synthetisch, erstellt, beschreibung, sprache, referenz, referenz_laenge_s,
referenz_sha256, kennzeichen "synthetisch" | einwilligung {person, datum, zweck, erteilt, nachweis?, widerrufen?},
herkunft {werkzeug, modell, lizenz, instruct, text, seed}}`. Referenz 5–30 s (länger wird auf 30 s gekürzt), 48 kHz mono.
- **Einwilligung:** Personenstimmen nur mit `einwilligung` (wer, wann, wofür, `erteilt: true`); ohne bzw. nach
  `widerrufen` ist die Stimme gesperrt (`verwendbar` false) – in App, Kern und MCP. Dateien aus `seedvc/examples/` (echte
  fremde Personen) werden über Pfad und SHA-256 abgelehnt und nie angeboten.
- **Pfade:** Standard `<werkstatt>/audio/seedvc`, `<werkstatt>/audio/qwentts` (+ `modelle/Qwen3-TTS-12Hz-1.7B-VoiceDesign`),
  `<werkstatt>/bin/deep-filter`; überschreibbar in `ton_werkzeuge.json` bzw. per `KNETOMATI_SEEDVC`, `KNETOMATI_QWENTTS`,
  `KNETOMATI_QWEN_MODELL`, `KNETOMATI_DEEPFILTER`. `werkzeug_status()` meldet Fehlendes in Alltagssprache
  (`WerkzeugFehlt` statt Absturz).
- **GPU:** `GpuSperre(zweck, lauf)` wartet (abbrechbar, `Lauf.max_warten_s`), solange `/tmp/knetomati_gpu.lock`
  (`KNETOMATI_GPU_SPERRE`) existiert, Port 8188 lauscht oder ein fremder Rechenprozess > 2 GB VRAM belegt; dann setzt sie
  die Sperre `{"wer": "Knet-O-MatI …", "seit", "pid"}` und entfernt nur die eigene. Fremde Prozesse werden nie beendet.
  Im Programm läuft höchstens ein Stimmen-Lauf (`aktiver_lauf()`).
- **Funktionen:** `stimmen_liste(projekt)`, `stimme_lade`, `stimme_aus_datei(projekt, datei, name, einwilligung, ort)`,
  `stimme_synthetisch(projekt, name, beschreibung, probetext, ort, sprache, lauf)`, `einwilligung_setzen`,
  `stimme_loeschen`, `umwandeln(projekt, tid, stimme, version, diffusion_steps, cfg_rate, tonhoehe_hs, lauf)`,
  `sprechen(projekt, stimme, text|tid|line_id, sprache, angleichen, lauf)`, `entrauschen(quelle, ziel)`,
  `Lauf` (`text`, `anteil`, `abbrechen()`), `UMWANDLUNG_REGLER`.
- **Versionen:** Umwandeln legt eine neue Version an (`quelle: "umwandlung"`, `basis` = Ausgangsversion, `umwandlung
  {werkzeug, lizenz, parameter, …}`, `stimme_herkunft`, `zielstimme`); Sprechen `quelle: "tts"` mit `tts {…}`. Tonhöhe
  wird nach Seed-VC mit rubberband verschoben (Formanten bleiben), weil das Tonhöhen-Modell von Seed-VC nicht geladen ist.
  Prüfpunkt `zielstimme` (Einwilligung gilt noch?) blockiert das Abnehmen wie `freigabe`; bei Umwandlungen muss die
  Freigabe der sprechenden Person `umwandlung: true` haben, bei `tts` ist keine Personen-Freigabe nötig. Die Lieferung
  trägt `nutzungsrechte.zielstimme` und `herkunft.umwandlung|tts`.
- **Aufnahme:** `ton.aufnahme_speichern(…, entrauschen=True)` nutzt deep-filter (nur Sprache) statt `afftdn`; fehlt es,
  bleibt afftdn (Vermerk in `automatik`).
- **Oberfläche:** Seite `ton_stimmen` („🎭 Stimmen“), Karte „Stimme umwandeln“ im Ton-Detail (nur Stimmen; „B: vorher“
  vergleicht mit der Basis), Zielstimme + 🎭/🤖 je Zeile und „Entrauschen“ in der Aufnahme. Ein Läufer je Fenster
  (`app/ui/ton/stimmen.laeufer(fenster)`) mit `LaufLeiste` (Fortschritt + Abbrechen).

## 10. Geräusche erzeugen, Varianten, Ton zum Clip (AU3) – `core/dienste/geraeusche.py`, `core/dienste/ton_clip.py`, `app/ui/ton/erzeugen.py`

- **Weg zur GPU:** `geraeusche.erzeugen(projekt, tid, prompt, dauer_s, varianten_, seed, steps, varianten_nr, basis,
  beschreibung, comfy=None, lauf=None)` benutzt `core.motoren.comfyui.ComfyUI` (dieselbe Steuerung wie TRELLIS).
  In der App läuft es als Job-Art **`ton`** der Warteschlange (`Warteschlange._job_ton`, Daten aus
  `geraeusche.job_daten(projekt, tid, prompt, …, auftrag?)`) mit deren ComfyUI-Instanz – nacheinander mit dem Kneten;
  die Warteschlange beendet ComfyUI, wenn keine KI-Arbeit (`KI_ARTEN = ("kneten", "ton")`) mehr wartet. Ohne `comfy`
  (MCP): läuft ComfyUI auf `KNETOMATI_COMFY_PORT` (Standard 8188), geht der Graph in deren Warteschlange; sonst
  `ComfyUI.starten()` und danach `stoppen()`. Abbrechen löscht den eigenen Graphen aus ComfyUIs Warteschlange bzw.
  unterbricht nur, wenn er gerade rechnet.
- **GPU-Sperre:** `/tmp/knetomati_gpu.lock` (`KNETOMATI_GPU_SPERRE`): fremde Sperre → warten (abbrechbar,
  `Lauf.max_warten_s`); läuft ComfyUI nicht, auch fremde Rechenprozesse > 2 GB. Während des Erzeugens
  `{"wer": "Knet-O-MatI Geräusche", "seit", "pid"}`; nur die eigene wird entfernt.
- **Workflow:** `<werkstatt>/audio/workflows/sa3_small_sfx_api.json` (sonst der gleiche eingebaute Graph); Platzhalter
  werden über die Knotentypen gefüllt (KSampler seed/steps, dessen positiver CLIPTextEncode, EmptyLatentAudio seconds,
  SaveAudio* filename_prefix). Modelle: `comfyui/models/{checkpoints,text_encoders}` oder `<werkstatt>/modelle/…`;
  `geraeusche.status()` meldet Fehlendes in Alltagssprache.
- **Versionen/Varianten:** je Variante eine Version, Manifest `variante` (Lieferpfad `{nr}`, zweistellig; enthält die
  Pfadvorlage kein `{nr}`, bekommt Variante ≥ 2 `_<nr>` angehängt), `quelle: "stable_audio_3_small_sfx"`,
  `erzeugung {herkunft, modell, textencoder, prompt, beschreibung, dauer_s, seed, steps, cfg, sampler, scheduler,
  workflow, comfyui}`, `lizenz` (`geraeusche.LIZENZ`). `ton.neue_version(basis=…)` übernimmt `variante`, `erzeugung` und
  die Lizenz der Basis (Regler, Neu-Erzeugen). Die Lieferung trägt `herkunft.erzeugung`. `geraeusche.varianten(projekt,
  tid)` → `{nr: [versionen]}`, `variante_anlegen` (gleiche Einstellungen, neuer Seed), `variante_aus_datei`.
  `ton.liste` hat `varianten` (Anzahl). Prüfpunkt `spitze` nennt bei Abweichung den Wert für den Lautstärke-Regler.
- **Ton zum Clip:** `ton_clip.ton_an_clip(projekt, bereich, modell, version, ton, clip, zeit_s, zustand, knoten, art,
  loop_id, id, ereignisse, entfernen, nur_pruefen)` → `{pfad, version, daten, fehler, warnungen, geschrieben}`;
  `ton_clip.gegen_modell(daten, modell_info(vd))` prüft Clip/Zeit/Knoten gegen `modell.glb`. Ereignisse tragen
  zusätzlich `ton: "ton:<id>"`. Das Ton-Objekt bekommt `bezug {modell, bereich, clip|zustand}`.
- **Zeilen:** `ton.zeilen_setzen` hält `line_id` je **Sprache** eindeutig (de/en mit gleicher ID);
  `ton.zeile_ton_setzen(projekt, line_id, tid, sprache?)`, `ton.zeilen_ton_id(zeile)` (`<line_id>` bzw.
  `<line_id>_<sprache>`). Stapel: `stimmen.sprechen_stapel(projekt, stimme, rolle?, line_ids?, sprache?, nur_ohne_ton,
  angleichen, lauf)` → `{gesprochen, fehler, dauer_s, angeglichen}`, ein Qwen-Prozess für alle Zeilen.
- **Oberfläche:** Übersicht „🎲 Geräusch erzeugen“ (und „🎲 Erzeugen …“ bei offenen Ton-Aufträgen), Detail
  „🎲 Neu erzeugen …“ (gezeigte Variante neu, Basis = gezeigte Version) und „➕ Variante anlegen“, Versionsliste
  „v<n> · Variante <k>“; Aufnahme „🤖 Alle Zeilen einer Figur …“ und „de | en nebeneinander“. `GeraeuschDialog`,
  `erzeugen.einreihen(fenster, kontext, tid, prompt, …)`, `erzeugen.neu_erzeugen(fenster, kontext, daten, tid?, auftrag?)`.
- **3D-Welt:** seit AU4 gebaut, siehe §11 (Zustands-Töne, Prüfpunkt „Ton-Beilage“: §12).

## 11. Ton am Clip in der 3D-Welt, Layout bei 1080p/125 % (AU4) – `app/ui/clip_ton.py`, `core/dienste/ton_clip.py`

- **Kern (ohne Qt):**
  - `ton_clip.wiedergabe(projekt, bereich, modell, version)` → `{clips: {clip: [ereignis …]}, zustaende: {…}, fehlt: [ids]}`.
    Jedes Ereignis ist die Kopie aus `beilagen/ton.json` plus `tid`, `name` (des Ton-Objekts), `lokal` (Master
    `ton.wav` je Variante, neueste nicht verworfene Version) und `bereich_s` ((start, ende) in s aus
    `loop_start_sample`/`loop_end_sample`/`sample_rate_hz`, sonst None). Je Clip nach `zeit_s` sortiert.
  - `ton_clip.lokale_dateien(projekt, tid)`, `ton_clip.ereignis_text(e, name)` („Name · bei 0,4 s · einmal · am Knoten X“),
    `ton_clip.ton_auswahl(projekt, modell, clip)` (Töne mit Version, ohne Stimmen; `passt` 2 = Bezug auf diesen Clip,
    1 = dieses Modell; `schleife`), `ton_clip.neue_id(projekt, bereich, modell, tid, clip, art, version)`
    (`<ton>_<clip>_<art>`, frei: `_2`, `_3` …), `ton_clip.knoten_pfade(glb_json)`; `modell_info` hat zusätzlich `pfade`.
- **Wiedergabe `ClipTon(ansicht, parent, ausgabe=None)`:** hört auf `Ansicht3D.clip_stand` ({name, zeit, dauer, laeuft,
  tempo, schleife, ende}) und rechnet mit einem 15-ms-Takt dazwischen weiter (abgewickelte Zeit = Durchlauf × Dauer +
  Zeit). Jedes Ereignis löst je Durchlauf genau einmal aus. `einmal` spielt eine zufällige Variante; `start` startet die
  Schleife `loop_id` (Anlauf von vorn, danach nur `bereich_s`); `stop` beendet sie (anderer Ton als beim Start: einmal
  als Auslauf). Pause, Ziehen am Regler, Stopp, anderer Clip, `hideEvent` der Seite und Stumm beenden alles; Clip-Ende
  ohne Schleife: Rest auslösen, Schleifen aus. Spieler = `app.ui.ton.spieler.Spieler` (QtMultimedia). Offscreen
  (`platformName` offscreen/minimal) oder `KNETOMATI_STUMM=1`: keine Spieler, nur `protokoll` und Signal
  `ausgeloest({id, art, clip, zeit_s, datei, stumm, aktion, loop_id})`. `laden(projekt, bereich, modell, version)`,
  `neu_laden()`, `ereignisse(clip)`, `anzahl()`, `stumm_setzen(an)` (Merker `clip_ton_stumm`), `probe(e)`,
  `alles_stopp()`, `laeuft()` (aktive Schleifen).
- **Oberfläche:** `TonKnoepfe(seite, clipleiste, clip_ton)`: „🔊 n“ bzw. „🔊+“ direkt hinter der Clip-Auswahl
  (`ClipLeiste.ton_knoepfe`), Hovercard listet die Töne; Klick ohne Ton öffnet `TonZuordnenDialog`, sonst ein Menü je
  Ton mit Probehören / Ändern … / In „Ton kneten“ öffnen (`fenster.ton_oeffnen`) / Entfernen und „➕ Ton zuordnen …“.
  „🔈 Ton an / 🔇 Ton aus“ steht unter der Bühne neben „Rechte Taste“ (nur wenn die Version Clip-Töne hat).
  `ClipLeiste.ton_markieren({clip: n})` setzt „🔊“ hinter Clips mit Ton im Ausklappfeld bzw. „· 🔊 n Töne“ in der Liste,
  `ClipLeiste.ton_marken([s])` zeichnet ▼-Marken auf den Zeitregler. `TonZuordnenDialog(seite, (p, b, m, v), clips, clip,
  zeit, knoten, ereignis?)`: Ton (passende mit ★ zuerst), Clip, Zeitpunkt (Vorgabe: Stelle des Clips), Art (Segment
  einmal / Schleife an / Schleife aus mit Erklärung), Knoten (Pfade aus dem GLB, frei editierbar; Vorgabe: im Prüfstand
  gewähltes Gelenk), Ampel aus `ton_an_clip(nur_pruefen=True)`. Ändern behält die ID, solange Clip und Art gleich
  bleiben; sonst neue ID und die alte wird entfernt. Ton-Detail: „🧊 Zum Modell“ (über `bezug`, nicht bei `zustand`).
- **Layout (Rest aus LA1):** Warte- und Rundenleiste stehen in `Ansicht3DSeite.leisten_reihe` nebeneinander. Sind beide
  sichtbar, sind sie kurz (`leisten_kompakt()`; `RundenLeiste.kompakt(an)` / `ist_kompakt()`: „📋 Runde n: … · x min“
  und „✓ Runde fertig“, der lange Text im Tooltip; Warteleiste „‹“/„›“). Die Werkzeugleiste kürzt Beschriftungen
  (`WERKZEUG_KURZ`: Begehen, Draht, Vergleich, Grau), wenn sie sonst umbräche. Fiele die Bühne unter `BUEHNE_ZIEL` = 300
  px, entfällt die Vergleichszeile („v2 gegenüber v1 …“, steht auch in „Modell & Prüfung“) und die Versionsleiste
  zeigt kleine Kacheln (`VERSIONEN_KLEIN` = 112). Ergebnis bei 1536×832 mit beiden Leisten: Bühne ≈ 320 px (einzeilige
  Clip-Leiste) bzw. ≈ 290 px (zweizeilige, z. B. bei langer Clip-Pose).

## 12. Zustands-Töne, Prüfpunkt „Ton-Beilage“, faster-whisper nur mit Audiodaten (AU5)

- **Zustände (Kern, ohne Qt):** `ton_clip.zustand_schluessel(name)` (Vergleich über `slug`: „Tür offen“ =
  „tuer_offen“), `ton_clip.zustand_kandidaten(zustand|name)` (id, Name, `zustand`; Art „ruhe“ zusätzlich `ruhe` und
  `intakt`), `ton_clip.zustand_namen(glb)` → `{Schlüssel: Anzeigename}` aus `zustaende.ermitteln(mit_schaden=True)` und
  `pruefstand.schaden_lesen` (immer mit `ruhe`/`intakt`). `modell_info(vd, mit_zustaenden=True)` hat dann `zustaende`;
  `gegen_modell` meldet unbekannte Zustände. `befunde_modell(daten, info)` → `[(fehler|hinweis, text)]`
  (Fehler: Clip/Zustand fehlt, Zeit außerhalb des Clips; Hinweis: Knoten unbekannt, kein GLB).
- **Wiedergabe:** `ClipTon.zustand_wechsel(quelle, zustand)` – Quelle `leiste` (Zustands-Chips,
  `Ansicht3DSeite.zustand_waehlen`) bzw. `pruefstand` (Signal `PruefstandPanel.zustand_gewaehlt`, Name des
  Schadenszustands). Spielt die Ereignisse mit passendem `zustand`: `einmal` beim Betreten, `start` = Schleife, solange
  der Zustand gilt (Dauerbetrieb; endet beim Wechsel derselben Quelle, außer der neue Zustand startet dieselbe
  `loop_id`), `stop` beendet sie (anderer Ton: Auslauf). Gleicher Zustand noch einmal: nichts. `zustand_merken(quelle,
  zustand)` merkt ohne Ton (Laden des Modells, per Clip erreichter Zustand, Öffnen des Prüfstands),
  `zustand_ende(quelle)` (Prüfstand zu) beendet ihre Schleifen. Eigene Spieler: `clip_stopp()` (Pause/Ziehen/anderer
  Clip) lässt Zustands-Töne weiterlaufen; `alles_stopp()` (Seitenwechsel, 🔇, neues Laden) beendet alles. 🔇 gilt auch
  hier (Protokoll mit `stumm`). Protokolleinträge tragen `zustand` und `quelle` (`clip` = None). Weiter:
  `zustand_anzahl()`, `zustand_ereignisse(zustand)`, `laeuft_zustand()`; `hat_toene()` zählt Zustands-Töne mit (der
  🔇-Knopf erscheint auch bei Modellen nur mit Zustands-Tönen).
- **Prüfliste:** `versionen.pruefliste` hat den Punkt **„Ton-Beilage“** aus `ton_clip.pruefpunkte(projekt, vd)` – nur
  wenn `beilagen/ton.json` existiert. `ok False`: kein gültiges JSON, Formatfehler (`ton.beilage_pruefen`, Text beginnt
  mit „Format:“), Clip bzw. Zustand fehlt im Modell, Zeit außerhalb des Clips. `ok None` (Hinweis): Knoten unbekannt,
  kein GLB, Ton-Objekt fehlt oder nicht je Variante abgenommen/bereitgestellt (`ton_clip.toene_pruefen(projekt,
  daten)`; Ereignisse ohne `ton` werden übersprungen). Sonst `ok True`. Text: „n Ton-Ereignisse (x am Clip, y am
  Zustand) …“.
- **Abgenommene Versionen:** `ton_clip.hinweis_abgenommen(vd)` → `HINWEIS_ABGENOMMEN` bzw. "". Der Dialog „Ton
  zuordnen“ zeigt ihn oben (`tz_hinweis_abgenommen`); die Live-Ampel bleibt davon unberührt. `ton_an_clip` liefert ihn
  beim Schreiben weiter in `warnungen`; die Meldung nach dem Dialog wiederholt ihn nicht als Warnung.
- **faster-whisper:** `transcribe` bekommt überall ein numpy-Array (`ton.transkribieren` liest die WAV selbst mit
  `pcm_lesen(rate=16000, mono=True)`, `Diktat.stop` nimmt die Aufnahme), nie einen Dateipfad – PyAV in der App-venv
  bricht beim Öffnen von Pfaden ab. `tests/test_au5.py` prüft alle Aufrufe per AST (erstes Argument `audio`) und mit Stubs.


## 13. Bauplan-Archiv und Rezeptbuch (WB1) – `core/dienste/bauplan.py`, `core/dienste/rezepte.py`, `app/ui/rezepte.py`

- **Bauplan je Version** (`bauplan.py`): Ordner `versionen/vN/erzeuger/` mit Kopien der Erzeuger-Skripte und
  `erzeuger.json` (`format` 1, `erstellt`, `dateien` [{datei, herkunft, sha256, groesse, rolle}], `bausteine`
  [{modul, datei, sha256}] = Programm-Module (nicht kopiert), `programm` {version, zweig, commit} (aus `.git` gelesen,
  kein git-Aufruf), `aufruf`/`aufrufe`, `parameter`, `notiz`, `rezept`, `quelle_text`, `fehlt`, `hinweise`,
  `nachgetragen`, `manifest_erstellt`). `erzeuger` steht in `versionsschutz.DATEN_ORDNER` (schreibgeschützt).
  Lieferungen und Pakete enthalten `erzeuger/` nicht.
  - `erzeuger_ablegen(vd, dateien, aufruf, notiz, parameter, rezept, wer)` – Dateien als Pfad oder {pfad, rolle};
    relative Pfade gelten ab der Knet-O-MatI-Wurzel (`KNETOMATI_WURZEL`, sonst über `programm/`). Vorhandener Bauplan:
    nur ergänzen; abgenommen + vorhanden → `VersionGeschuetzt`. Schreibt `manifest.bauplan` (Kurzfassung) und bei
    abgelegten Versionen einen Eintrag in `manifest.nachtraege`.
  - `bei_ablage(vd, daten)` – aus `versionen.manifest_schreiben` (vor dem Schreiben des Manifests): Skripte aus
    `manifest_texte(man)` (`parameter.erzeuger|werkzeug|skript`, `skripte[]`, `eingaben[]`, `parameter.kupplung.modul`)
    plus das Hauptskript, wenn es außerhalb von `programm/` und außerhalb der Python-Umgebung liegt. Nie ein Fehler;
    `KNETOMATI_BAUPLAN=aus` schaltet ab. Ein Bauplan aus einem früheren Manifest (nach `ersetzen_vorbereiten`) wird ersetzt.
  - `pfade_aus_text(text)`, `aus_manifest(man)`, `module_im_code(code)`, `nachtragen(vd, nur_pruefen=True)` (meldet
    Skripte, die nach dem Ablegen geändert wurden), `lesen(vd, mit_inhalt)`, `pruefen(vd)`, `pruefpunkt(vd, man)`.
  - Prüfliste: Punkt **„Bauplan“** – `ok None` „Bauplan fehlt …“ bei Weg skript/prozedural bzw. Manifest mit
    Skript-Text, `ok True` mit Zahl der Skripte und Bausteine, `ok False` bei fehlender/geänderter Kopie.
- **Rezepte** (`rezepte.py`): Datensatz je Ordner `<id>/` (`rezept.json`, `README.md`, `vorlage.py`, `vorschau/*.png`,
  bei eigenen/importierten `status.json` {freigabe: freigegeben|zu_pruefen|vorschlag, aktiv, herkunft, geprueft}).
  Orte `mitgeliefert` (`programm/rezepte/`), `werkstatt` (`<werkstatt>/daten/rezepte/`), `projekt` (`<projekt>/rezepte/`);
  Vorrang Projekt > Werkstatt > mitgeliefert, für die KI nur unter den nutzbaren (aktiv + freigegeben).
  `alle`, `suchen(text, art, schlagwort, projekt, nur_nutzbar)`, `finden`, `holen(id, projekt, fuer_ki)` (+ readme,
  vorlage, aufruf_lokal, vorbilder), `anlegen(daten, vorlage, readme, projekt, ort, von, freigegeben)` (von „ki“ →
  Vorschlag), `freigeben`, `aktiv_setzen`, `loeschen` (nach `daten/rezepte/_geloescht/`), `vorbild_eintragen`,
  `vorbild_entfernen`, `vorbilder(rezept, projekt)` (eingetragen in `<projekt>/rezepte/_vorbilder.json` + automatisch:
  abgenommene/bereitgestellte Versionen, deren `erzeuger.json` das Rezept nennt).
  Austausch: `export_pruefen(ids)` (private Pfade, E-Mails, Projektnamen, Vorbilder) → `exportieren(ids, ziel,
  mit_bildern, mit_vorbildern, trotz_warnungen)` schreibt `<ziel>.knetrezept` (ZIP: `knetrezept.json` mit sha256 je
  Datei; keine `status.json`); `datei_lesen(datei)` prüft Format, Pfade, Größen, Prüfsummen; `importieren(datei, ort)`
  legt mit `freigabe: zu_pruefen` ab (gleiche id → `<id>_import`), führt nie Code aus.
- **Vorlagen** nutzen `werkzeuge/blender/_rezept.py`: `start(standard)`, `teil(art, parameter, pos, drehung, name)`
  (Registry-Baustein, Anker in Dateiachsen), `verschieben`, `leeren`, `ende(aus, budgets, datei)`, `ergebnis(aus,
  budgets)`, `glb_dreiecke(pfad)` (sichtbare Dreiecke ohne `-colonly` und ohne versteckte Zustandsknoten).
- **Oberfläche:** `WissenAnsicht` hat zwei Bereiche (`bereich_zeigen(0|1)`: 📝 Notizen, 📖 Rezepte).
  `app/ui/rezepte.RezepteAnsicht`: Art-Auswahl, Suche, Liste, Detail (Chips Ort/Freigabe/Herkunft, Warnung bei fremdem
  Code, Budgets, Parameter, Tipps, Vorschaubilder), Vorbilder (In 3D öffnen, Bauplan ansehen), `CodeDialog` (nur lesen),
  Import per Datei oder Drag & Drop (`importieren_datei`), `ExportDialog` + `exportieren_mit` (Warnungen vorher bestätigen).
- **MCP:** `core/dienste/rezepte_mcp.py` (`rezepte_suchen`, `rezept_holen`, `rezept_anlegen`, `rezept_vorbild`,
  `bauplan_ablegen`, `bauplan_nachtragen`, `bauplan_lesen`). Tests: `tests/test_wb1.py`.
