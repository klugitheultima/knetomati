# Knet-O-MatI per MCP

Server: `python mcp_server.py` (stdio). Einrichten: `claude mcp add --scope user knetomati --env KNETOMATI_WERKSTATT=<werkstatt> -- <venv>/bin/python <pfad>/programm/mcp_server.py`
(fertige Befehle für Claude Code und Codex mit den richtigen Pfaden: in der App unter ⚙ Einstellungen → KI-Verbindung).
Es gibt **kein** Werkzeug zum Abnehmen; das macht Timo in der App.

## Werkzeuge
| Werkzeug | Zweck |
|---|---|
| `projekte`, `projekt_baum` | Überblick über Projekte, Bereiche, Modelle, Versionen |
| `auftraege`, `auftrag_lesen`, `auftrag_anlegen` | Aufträge lesen / neu anlegen (Status eingang). `auftrag_anlegen` nimmt auch `materialplaetze` (siehe unten) |
| `modell_lesen` | Vorbereitung: Einstellungen, Anweisung, Quellen (absolute Pfade) mit Bild-Markierungen, Versionen mit Manifest und 3D-Markierungen, Vorschau-PNGs; liefert Eingabebild und letzte Vorschau (≤ 1024 px) als Bild; `ansichten` listet alle Bildquellen mit Ansicht (vorn, seite …) und Kennzeichen `hauptbild` – geknetet wird nur das Hauptbild, die übrigen Ansichten sind Vorlage fürs Bauen |
| `modell_info` | Manifest und GLB-Daten (Dreiecke, Maße in m) einer Version |
| `bild_bearbeitet_ablegen` | bearbeitete Bildfassung als neue Eingabe ablegen (wird aktuelle Eingabe) |
| `auftrag_freigeben` | Status freigegeben, optional Einstellungen/Anweisung setzen; das offene Programm knetet |
| `version_bewerten` | Prüfliste (Budget, Maße, Lizenz) einer Version |
| `markierung_erledigt` | Bild- (ohne `version`) oder 3D-Markierung (mit `version`) abhaken, mit Notiz |
| `kneten` | Schnellweg: Bild + Anweisung → Modell + freigegebener Auftrag (Projekt „Schnelltests“). Optional `qualitaet` (`schnell` = 512, `gut` = 1024, Standard), `max_dreiecke`, `masse` (Liste `{was, wert, wert2, einheit, art}`), `materialplaetze` (Liste, siehe unten); sie gehen über `auftrag_freigeben` in die Einstellungen. Reicht der Grafikspeicher nicht, rechnet das Programm automatisch eine Stufe tiefer (1024 → 512) und vermerkt es im Manifest (`hinweise`, `rueckfall`) |
| `baugruppen_wissen` | Wann zerlegen? Allgemeine Regeln + passende Modellarten zu einem Text (Stichworte), mit prozeduralen Bausteinen, abzutrennenden Teilen und Standard-Bewegungen. Nur lesen |
| `baugruppe_bauen` | Aus einer Version (KI-Form) und einer Teileliste eine neue Version als Baugruppe bauen (Blender, keine GPU, etwa eine Minute). `nur_pruefen: true` prüft nur die Spec. Liefert Teile, Dreiecke, Maße und die Prüfliste |
| `freilauf_pruefen` | Freilauf eines Gelenkteils: `beweglich` (Knotenpfad samt Kindern) dreht um `achse` (Punkt: Standard Knotenlage) von `von` bis `bis` in `schritt` Grad; je Stellung kleinster Abstand und Durchdringung gegen `fest` (Standard alle anderen Netze), dazu `frei`, `kleinster_abstand_m`, `schlechteste_pose`. `luft` = geforderter Mindestabstand. Nur lesen, numpy, keine GPU (`core/dienste/freilauf.py`) |
| `gelenke_lesen` | Alle Gelenke eines Modells (GLB-extras `knetomati.beweglich`/`gelenk_fuer`, `teile.json`, Skelett-Knochen, Sockel mit extras `yaw_min_deg`/`yaw_max_deg`/`pitch_min_deg`/`pitch_max_deg`, Teile, die nur in Clips bewegt werden) mit Art, Achse, Drehpunkt, Grenzen (`grenzen_quelle`: glb, extras, clip), Eltern und abhängigen Grenzen (z. B. `senkung_grenzen`), dazu die Animations-Clips mit Dauer. Nur lesen (`core/dienste/gelenke.py`) |
| `bewegung_pruefen` | Durchdringung beim Bewegen: `gelenk` über seinen Bereich (optional `stellung` anderer Gelenke, z. B. Turm auf 180°) oder `clip` Bild für Bild; Paare, die sich schon in der Grundstellung berühren, zählen nicht (`verbunden`). Ergebnis: `kleinster_abstand_m`, `beruehrt_bei`/`bilder_mit_schnitt`, `betroffen` (Teile mit Ort). Nicht für Figuren mit Skin. Nur lesen |
| `lieferungen` | bereitgestellte Modelle |
| `spiel_verbindung` | wie das Projekt mit seinem Spiel verbunden ist: `art` `session` (eigene Spiel-Session holt ZIP-Pakete aus `lieferungen/` ab; `name`, `adresse` für Nachrichten), `ordner` (Spielordner nur lesen) oder `keine`; dazu `verbunden`, `lieferordner`, `text`. Quelle: `[spiel]` in `projekt.toml` |
| `paket_bauen`, `pakete_exportieren`, `paket_pruefen` | Lieferpakete: eine Lieferung als ZIP mit `paket.json` (Dateiliste mit Art, Größe, sha256; Detailstufen, Varianten, Beilagen, Lizenz) bauen, einzeln/Auswahl/`"alle"` (neueste Version je Modell) exportieren, wahlweise als Sammel-ZIP (`sammel: true`), und ein ZIP prüfen. Deterministisch. Siehe `core/dienste/pakete.py` |
| `rundum_ansehen`, `rundum_ansicht_ausschneiden`, `rundum_als_quelle` | 360°-Fotos (Equirect, Doppel-Fischauge, `.insp`): ansehen (Equirect-Vorschau, 8 Ansichten, Fassaden-Vorschläge), perspektivische Ansichten ausschneiden (`yaw`/`pitch`/`fov`/`breite`/`hoehe`), eine Ansicht als Quelle ins Modell übernehmen (Lizenz eigen, Ausschnitt und Stitch-Parameter unter `rundum`). Siehe `core/dienste/rundum.py` |
| `feedback_liste`, `feedback_holen`, `feedback_status` | Rückmeldungen der Nutzer |
| `ki_anmelden`, `chat_lesen`, `chat_schreiben`, `chat_offen`, `chat_warten` | Werkstatt-Chat mit Timo (siehe unten) |
| `runde_lesen` | Bewertungsrunde lesen: alle Rückgaben/Wünsche einer Runde über alle Modelle, mit Querbezügen (siehe unten) |
| `rezepte_suchen`, `rezept_holen` | Rezeptbuch (WB1): erprobte Bauweisen je Modellart suchen (Art, Schlagwort, Volltext) und ein Rezept vollständig holen – Bausteine, Budgets, Parameter, Tipps, README, **Vorlage-Code** mit Aufrufzeile, mit `projekt` auch Vorbilder (abgenommene Versionen mit Bauplan, Vorschaubild). Nur freigegebene, aktive Rezepte. Siehe unten |
| `rezept_anlegen`, `rezept_vorbild` | Neues Rezept **vorschlagen** (erst nach Timos Freigabe nutzbar) bzw. eine gelungene Version als Vorbild eines Rezepts eintragen (`entfernen: true` trägt aus) |
| `bauplan_ablegen`, `bauplan_lesen`, `bauplan_nachtragen` | Bauplan-Archiv: Erzeuger-Skripte einer Version nach `versionen/vN/erzeuger/` (Kopien + `erzeuger.json`), lesen (`inhalt: true` mit Code) und für bestehende Versionen aus dem Manifest-Text nachtragen (Standard nur prüfen, `schreiben: true` legt ab; ohne `modell` ganzes Projekt/Bereich) |
| `wach_halten`, `wach_freigeben`, `nachtbetrieb_status` | Nachtbetrieb: „ich arbeite noch“ sagen (Wach-Sperre), wieder freigeben, und abfragen, worauf der Nachtbetrieb wartet. Siehe unten |

## Werkstatt-Chat (Modellbau-KI)
Modellarbeit läuft als Chat: Timo schreibt (oder diktiert) in der App, die Modellbau-KI arbeitet die Nachrichten über MCP ab.
EIN Chat je Projekt (`projekte/<id>/chat.jsonl`, nur anhängen, mit Dateisperre gegen gleichzeitiges Schreiben von App und
MCP) plus ein allgemeiner ohne Projekt (`daten/chat/chat.jsonl`). Nachricht: `nr` (Lesezeiger), `id`, `zeit`,
`von` (`timo` | `ki` | `spiel` | `system`), `name`, `text`, `bilder` / `bilder_pfade`, `bezug` {projekt, bereich, modell,
version, auftrag, markierung}, `art` (nachricht | wunsch | status | notiz), `arten` (Kategorie: form, oberflaeche, teile,
detailgrad), `pose`, `antwort_auf` [ids], `frage`, `braucht_antwort`; zu Bewertungsrunden `runde`, `runde_ende`,
`runde_modelle`, `plan_runde`, `plan_ok` (siehe „Bewertungsrunden“).

Automatisch im Chat: jeder Wunsch beim „Nachbessern“ (eine Timo-Nachricht je Markierung bzw. Anmerkung, mit Bild der Stelle
beim Markieren oder der Vorschau, Kategorie und Pose), neue Aufträge und Statuswechsel (freigegeben, in Arbeit,
„vN liegt zur Abnahme“ mit Vorschaubild, bereitgestellt, verworfen, zurück, „🔗 Zusammengeführt“), `auftrag_bearbeitung` („KI arbeitet daran“).
Verlaufseinträge mit `hinweis: true` (Notiz ohne Statuswechsel, z. B. „… ist hier zusammengeführt“) erscheinen als
„📝 Hinweis“ (`art: notiz`), nie als Wunsch oder neues „zurück“. Ein zusammengeführter Auftrag lebt im Auftrag
`zusammengefuehrt_in` weiter; Wünsche zum Modell gehören in den führenden Auftrag.
Eine Notiz, die du über den MCP-Server in den Verlauf schreibst, erscheint als KI-Nachricht. Den alten Verlauf aller
Aufträge übernimmt die App beim ersten Start einmal (ohne Duplikate; die Aufträge bleiben unverändert).

| Werkzeug | Zweck |
|---|---|
| `ki_anmelden(name, art)` | Als Modellbau-KI anmelden (`art`: claude-code \| codex \| sonstige). Timo sieht „🟢 <name> verbunden – zuletzt aktiv vor …“. Herzschlag: jeder Aufruf und `chat_warten` halten ihn frisch; endet der Server-Prozess, gilt die KI als getrennt |
| `chat_offen(projekt?)` | Timo-Nachrichten ohne Antwort (`an_ki`, mit Bildern) und deine noch offenen Rückfragen (`fragen_an_timo`). Ohne `projekt`: alle Chats. Läuft eine Bewertungsrunde: zusätzlich `runde_laeuft: true`, `runden` {projekt: Stand} und `runden_hinweis` |
| `chat_lesen(projekt?, seit?, modell?, bereich?, auftrag?, von?, grenze?, bilder?)` | Verlauf lesen; `seit` = `nr` (oder ISO-Zeit), Antwort mit `letzte_nr` |
| `chat_schreiben(text, projekt?, bezug?, bilder?, antwort_auf?, frage?)` | Antworten (`antwort_auf` = IDs, damit gelten sie als beantwortet), Rückfragen (`frage: true`), Bilder als Pfade (werden verkleinert kopiert). Mit `bezug.modell` zeigt die App ein klickbares Schild „modell vN“ |
| `chat_warten(projekt?, timeout?, seit?)` | Blockiert, bis Neues kommt (nicht von dir) oder `timeout` (Standard 50 s, höchstens 900 s) um ist. Kein Dauerabfragen: der Server prüft alle 0,5 s nur Dateigröße/-zeit. Gib den `stand` der Antwort beim nächsten Mal als `seit` mit. Immer dabei: `runde_laeuft` (und bei true `runden`). Während des Wartens schließt der Server abgelaufene Runden ab – die Abschlussnachricht weckt dich |
| `runde_lesen(projekt, runde?, bilder?)` | Eine Bewertungsrunde (Standard: die letzte) komplett, siehe unten |

Beantwortet ist ein Wunsch durch `chat_schreiben(antwort_auf=[id])` oder – bei 3D-Markierungen – durch `markierung_erledigt`.
Codex bricht Werkzeuge standardmäßig nach 60 s ab: `tool_timeout_sec` in `config.toml` erhöhen (der Schnipsel in den
Einstellungen setzt 900) oder `chat_warten` mit kurzem `timeout` aufrufen. Ein allgemeiner Beispiel-Startauftrag für die
Sitzung liegt in `doku/modellbau_session_beispiel.md`; die App zeigt den Startauftrag aus einer frei wählbaren Datei
(Standard `<werkstatt>/../planung/modellbau_session.md`, oder Umgebungsvariable `KNETOMATI_STARTAUFTRAG`).

### Gespräche aus dem schwebenden Chat (CH1)
Timo kann auf jeder Seite über den schwebenden Chat fragen oder diskutieren. Solche Nachrichten tragen zusätzliche Felder:
`gespraech` (Faden-ID), `gespraech_art` (`frage` | `umsetzen`), `anhaenge` (Kontext, den Timo hineingezogen hat:
Modell/Version, Auftrag, Rezept, Bild, Datei, Wunsch, Seite) und gegebenenfalls `an`.

* `gespraech_art = frage` (❓ Frage/Diskussion): **nur antworten, nichts bauen**. `chat_offen`/`chat_warten` liefern dann
  `frage_hinweis`. Gebaut wird erst nach einer Nachricht mit `gespraech_art = umsetzen` im selben Gespräch (Timos Knopf
  „🛠 so umsetzen“, `art: wunsch`, `antwort_auf` = deine Antwort).
* Antworten mit `antwort_auf` landen automatisch im Gespräch der beantworteten Nachricht.
* `an = planer`: Fragen an den Planer (Programmentwicklung). `chat_offen` und `chat_warten` liefern sie nie, `chat_lesen`
  zeigt sie zur Information. Wie der Planer geweckt wird und antwortet: `doku/PLANER_BENACHRICHTIGUNG.md`.

### Bewertungsrunden (RU1)
Timo geht in „Entscheiden“ (oder in 3D) mehrere Modelle nacheinander durch und bezieht sich dabei auf andere („Scheiben
wie beim Kleinwagen“). Alles, was er in einem Rutsch entscheidet, ist eine **Runde** (`projekte/<id>/runden.jsonl`,
nur anhängen: Urteile `zurueck` | `neu_kneten` | `farben` | `abgenommen` | `verworfen`, Lebenszeichen, Ende).

* Start: das erste Urteil in der App (Nachbessern, Abnehmen, Verwerfen). Timos Nachrichten während der Runde tragen `runde: n`.
  Neue Urteile, Nachrichten und Markierungen verlängern sie.
* Ende: Timo drückt „Runde fertig – an die KI“ (Leiste oben in Entscheiden/3D) oder 5 Minuten kommt nichts Neues.
  Dann schreibt das Programm „🏁 Runde n abgeschlossen: 3 Rückgaben, 2 Abnahmen …“ mit einer Zeile je Modell
  (`von: system`, `runde_ende: true`, `runde_modelle`). Waren Rückgaben an die KI dabei, steht sie in `chat_offen`
  (`an_ki`), bis du mit `antwort_auf` darauf antwortest.
* Solange `runde_laeuft: true` gilt: **nicht bauen**, weiter `chat_warten`.
* Nach dem Abschluss: `runde_lesen(projekt)` → je Modell `urteil` (mit Version, Auftrag), `wuensche` (Text, `kategorie`,
  `markierung` mit Punkt/Text, `bilder_pfade`, `pose`, Version, Auftrag) und `querbezuege`; dazu
  `nachrichten_ohne_modell`, eine Liste aller `querbezuege` (`von_modell`, `wunsch_id`, `modell`, `treffer`, `art`:
  name | wort, ggf. `version` bei „Kleinwagen v2“), `bezugs_chats` (letzte Chat-Nachrichten der genannten Modelle) und
  `abschluss_nachricht`. Querbezüge erkennt das Programm an Modell-ID, Modellname und Auftragstiteln, auch gebeugt
  („Paletten“, „beim Kleinwagen“) und als Wortende („Holzkisten“ → Titel mit „Kiste“); Allerweltswörter zählen nicht.
* Dann den **Plan zur Runde** schreiben: `chat_schreiben(projekt, text, antwort_auf=[abschluss_nachricht])` – je Modell,
  was du änderst, darunter „Querbezüge“. Das Programm markiert die Nachricht als `plan_runde: n`; die App zeigt sie als
  hervorgehobene Karte „📋 Plan zur Runde n“ (auch in der Chat-Leiste jedes Modells der Runde). Timo kann mit
  „✓ passt, los“ bestätigen (Timo-Nachricht mit `plan_ok: n`, `antwort_auf` = dein Plan) – optional, du darfst auch
  ohne Bestätigung starten.

## Nachtbetrieb und Wach-Sperren
Ist in der App der Schalter **Nachtbetrieb** an, knetet sie alle freigegebenen Aufträge fertig und schaltet danach den Rechner aus
(nach 2 freien Prüfungen im Abstand von 30 s und einem Countdown von 2 Minuten). Fehler halten das Ausschalten nicht auf.
Arbeitest du als KI-Sitzung länger, ohne dass ein Job in der Warteschlange liegt (z. B. Bild bearbeiten, Ergebnis prüfen):
- `wach_halten(wer, bis)`: legt `werkstatt/wach/<wer>.json` = `{wer, seit, bis, pid}` an. `bis` = ISO-Zeit oder Minuten ab jetzt, ohne `bis` höchstens 12 h.
  Die `pid` ist die des MCP-Servers: endet deine Sitzung, gilt die Sperre nicht mehr.
- `wach_freigeben(wer)`: Sperre löschen, sobald du fertig bist.
- `nachtbetrieb_status()`: an/aus, `wartet_auf` (z. B. „wartet auf: 2 Jobs, 1 Wach-Sperre (FZ6)“), alle Sperren mit `gilt`/`grund`,
  Bilanz der Nacht, letzte Prüfung der App, `ausschalten_gesperrt` (Testumgebung).
Andere Programme dürfen die Datei auch selbst anlegen. Abgelaufene Sperren, Sperren mit totem Prozess und unlesbare Dateien gelten nicht.
Protokoll: `werkstatt/logs/nachtbetrieb.log`.
Schließt Timo das Fenster bei eingeschaltetem Nachtbetrieb und wählt „Fertig machen / im Hintergrund warten, dann Rechner aus“,
läuft die App unsichtbar weiter (Symbol im Systembereich). Sie holt weiter Freigaben ab und wartet auch auf Wach-Sperren.
Deine Sperre gilt also auch dann, wenn das Fenster zu ist.

## Materialplätze
`kneten` und `auftrag_anlegen` nehmen `materialplaetze` an, z. B. `["ConcreteDark", "Concrete", "Steel", "Team", "LightWarm"]`. Das steht im Auftrag (`auftrag.json`: `materialplaetze`; `auftrag.md` unter „Vorgaben“: `- materialplaetze: A, B, C`).
Nach dem Kneten (Anpassen, Reduzieren) ordnet das Programm jede Fläche per Farbe einem Platz zu und legt je Platz ein benanntes Material an. Team-Plätze sind umfärbbar markiert (neutrale Blankofarbe). Die Version bleibt ohne Materialien erhalten, wenn dieser Schritt scheitert; die Warnung steht im Manifest (`materialzuordnung.warnungen`). Fehlt das Feld, liest das Programm notfalls „Materialplätze A, B und C.“ aus dem Freitext.
`modell_info` zeigt im Manifest `materialien` und `materialzuordnung` (`anteile`, `nicht_gefunden`, `umfaerbbar`, `warnungen`); `version_bewerten` hat den Punkt „Materialplätze“. Plätze, die das Modell nicht hergibt, lassen sich in der App über „Diese Fläche = …“ nachlernen.

## Baugruppen (Modell aus Teilen)
Die Bild-KI liefert einen Klumpen. Dünne, begehbare, regelmäßige Teile (Treppen, Leitern, Geländer, Rohre, Ösen) kann sie
schlecht; bewegliche Teile (Türen, Klappen, Räder, Türme) braucht das Spiel einzeln. Darum:
1. `baugruppen_wissen(text=<Titel + Anweisung>)` lesen und entscheiden, ob zerlegt wird.
2. KI-Version ansehen (`modell_lesen`, `modell_info`: `masse_m`, `bbox`), Lagen und Maße der Teile ableiten.
3. `baugruppe_bauen(projekt, bereich, modell, quell_version, teile, nur_pruefen=true)`, dann ohne `nur_pruefen`.
4. `version_bewerten`: Punkt „Teile“ (alle da, Namen eindeutig, bewegliche mit Drehpunkt). Timo nimmt ab.
`kneten` und `auftrag_anlegen` nehmen `teile` ebenfalls; dann baut das Programm nach dem Kneten automatisch eine zweite
Version als Baugruppe (scheitert das, bleibt die KI-Version mit Hinweis).

Nachbessern einer Baugruppe in der App: „Form / 3D“ knetet nur den KI-Rumpf neu (Seed und Stufe des Rumpfs) und baut
die Baugruppe mit derselben `teile.json` neu; „Oberfläche & Farbe“ ordnet nur die Farben des Rumpfs neu zu und baut
danach ebenso neu. „Teile“ knetet nicht: Der Auftrag kommt mit Art `teile` zu dir zurück. Dann `teile.json` der
Version lesen, anpassen und `baugruppe_bauen` mit `quell_version` = Rumpf (Manifest `quell_version`) aufrufen.
Neue Versionen tragen im Manifest `basis_version` (aus welcher Version nachgebessert wurde) und `nachbessern_arten`.

Teil (Meter, Dateiachsen, Y oben, Front −Z):
```json
{"name": "Tuer_links", "art": "ki | prozedural | abgetrennt | anker",   // anker: leerer Knoten, "anker_art": "licht|auspuff|kamera"
 "baustein": "wendeltreppe", "parameter": {},                 // nur prozedural (Bausteine: wendeltreppe, treppe_gerade, leiter, gelaender, podest, rohr, ringoese; Fahrzeug: rad, leuchte, fuge, sticker_flaeche, kette; Strecke siehe bausteine.md)
 "quelle": {"art": "box", "min": [..], "max": [..]},           // nur abgetrennt: Trennregel (art box|ebene|zylinderschale|kugel|lose_teile|material|farbe)
 "ersetzt": {"name": "KI_Treppe", "art": "zylinderschale", …}, // optional: KI-Fassung aus der KI-Form entfernen
 "position": [x, y, z] | {"von_trennung": "KI_Treppe", "index": 0, "anker": "mitte|unten|oben", "versatz": [0, 0, 0]},
 "drehung": [rx, ry, rz],                                      // Grad, Euler XYZ
 "eltern": "Rumpf",                                            // Standard: das KI-Teil
 "beweglich": {"art": "scharnier|schiene|drehen", "achse": [0, 1, 0], "punkt": [x, y, z], "grenzen": [0, 75]} | null,
 "material": "SteelDark", "kollision": "einfach | genau | null", "umfaerbbar": false}
```
Höchstens ein Teil `ki` (der Rest der KI-Form, meist „Rumpf“). Namen: Buchstaben, Ziffern, `_`; nicht auf Godot-Suffixe
(`_col`, `_wheel`, …) enden. In der GLB: Wurzelknoten = Modell-ID, darunter je Teil ein Knoten; bewegliche Teile hängen
unter `<Name>_Gelenk` (liegt im Drehpunkt), Kollision als Kind `<Name>_Kollision-colonly`/`-convcolonly`;
`extras.knetomati` je Knoten (teil, art, beweglich, material, umfaerbbar). Manifest: `quelle: "baugruppe"`, `quell_version`,
`teile` (Name, Art, Dreiecke, Eltern, Position, beweglich, Gelenk); die volle Spec liegt in `teile.json` der Version.
Fahrzeuge: Räder heißen `Wheel_FL/FR/RL/RR` (Zweirad `Wheel_F/R`), Ursprung Nabe, `"rad": {"durchmesser": …}` als festes
Datum. Einen Startvorschlag (KI-Räder raus, `rad`-Bausteine an die geschätzten Radmitten) liefert
`core.dienste.baugruppen.fahrzeug_raeder_vorschlag(glb, {"vorne": "-z", …})` (noch kein eigenes MCP-Werkzeug).
Ziel Three.js (`[projekt] ziel = "threejs"` oder Engine `web`): Kollision als leerer Knoten `<Name>_Kollision` mit Daten
in den extras statt Godot-Suffix.
Für Engines mit festen Knotenpfaden: Teilname als Pfad (`"A/B/C"`, `"/A"` = oberste Ebene), Teilfelder `extras`,
`ursprung`, `verbinden`, `drehung_lokal` (absolute lokale Grunddrehung/Ruhepose des Knotens: `[x, y, z, w]`,
`[rx, ry, rz]` Grad oder `{"achse": [1, 0, 0], "winkel_rad": 0.62}`; Lagen bleiben Weltangaben, Kinder ohne eigene
Angabe haben lokal keine Drehung; Clip-Spur `"absolut": true` = Winkel ist die ganze lokale Drehung); Argumente `clips` (Drehspuren → glTF-Animationen) und `export` (`wurzel: false`,
`gelenke: "im_teil"`, `kollision: false`, `szene_extras`, `max_dreiecke`, `max_surfaces`, `grenzschutz`,
`ausrichtung`). Standardwerte je Projekt/Bereich: `projekt.toml [baugruppen]`, `bereich.json "baugruppen"`.
Mehr: `planung/technik/baugruppen.md`.

## Empfohlener Ablauf („prüf das Projekt und setz meine Anmerkungen um“)
1. **Vorbereitung lesen:** `projekt_baum`, `auftraege(status=eingang)`, dann `modell_lesen` je Modell. Anweisung, Einstellungen und Markierungen (Bild und 3D) beachten, Bilder ansehen.
2. **Bild ggf. bearbeiten:** Datei außerhalb der Werkstatt erzeugen, mit `bild_bearbeitet_ablegen` (mit Notiz) ablegen. Originale bleiben erhalten.
3. **Freigeben:** `auftrag_freigeben` (ggf. angepasste Einstellungen/Anweisung). Das geöffnete Knet-O-MatI holt den Auftrag ab.
4. **Ergebnis prüfen:** `modell_lesen` / `modell_info` für die neue Version, `version_bewerten` für die Prüfliste.
   Wünsche aus dem **Prüfstand** (3D-Ansicht) tragen zusätzlich `zustand` (Schadenszustand, z. B. `platt`), `pose`
   (`quelle: "pruefstand"`, Gelenkstellungen `gelenke` oder `clip` + `zeit`) und `bild` (Bildausschnitt, Pfad relativ
   zum Versionsordner). Der Wunsch gilt für genau diesen Zustand bzw. diese Stellung. `kamera.ego = true` heißt: in
   der Ego-Kamera gesetzt, `kamera.pos` ist die Augenposition (1,7 m über dem Boden).
5. **Markierungen abhaken:** erledigte mit `markierung_erledigt` und kurzer Notiz.
6. **Timo melden:** Ergebnis zusammenfassen und zur Abnahme in der App bitten (Status „abnahme“).

## Ton kneten (AU1)

Ton-Objekte (Geräusch `sfx`, `stimme`, `musik`, `ambiente`) liegen getrennt von den 3D-Modellen unter
`<projekt>/ton/<bereich>/<id>/versionen/v<n>/` (Master `ton.wav` 48 kHz/24 bit, `manifest.json`, Wellenform).
Im Chat und in Aufträgen heißt ein Ton-Objekt `ton:<id>` (Bezug `{"bereich": "ton", "modell": "ton:<id>", "version": n,
"markierung": nr}`); Aufträge für Töne haben `"ziel": "ton"`.

- `ton_liste(projekt, art?, zeilen?)` – Töne mit Status, Länge, LUFS, True Peak; `zeilen=true` auch die Aufnahmeliste.
- `ton_ansehen(projekt, ton, version?, spektrogramm?)` – Kennzahlen, Prüfpunkte gegen das Profil, Regler, Wünsche mit
  Zeitstelle (`zeit_s`) und die Wellenform als Bild (Wünsche als Linien); optional das Spektrogramm. So „hörst“ du ohne Ohren.
- `ton_bearbeiten(projekt, ton, regler, version?, notiz?, wunsch_erledigt?)` – Regler (`lautstaerke_db`, `tonhoehe_hs`,
  `tempo`, `hoehen_db`, `tiefen_db`, `hall`, `funk`, `einblenden_s`, `ausblenden_s`, `trim_anfang_s`, `trim_ende_s`) →
  neue Version zur Abnahme. Bei Stimmen sind `funk` und `hall` nur Vorhören: geliefert wird trocken.
- `ton_anlegen(projekt, art, datei? | text?, …)` – Datei → Ton-Objekt v1 (Musik braucht `lizenz`); Text bei `stimme` →
  Zeile der Aufnahmeliste (`line_id`, `rolle`, `sprache`, `untertitel`), Timo spricht sie ein; sonst Ton-Objekt + Auftrag.

Regeln (Vorgaben der Spiel-Session): keine automatische Normalisierung bei SFX und Sprache – Lautheit messen, mit
`lautstaerke_db` angleichen, nur wenn es nötig ist. Ziele je Klasse: Sprache −16, Bewohner −20, Gewirr −26,
Maschinenschleife −22, Atmo −26 LUFS-I (±2), kurze SFX Spitze −6 bis −3 dBFS, alles ≤ −1 dBTP. Musik bleibt original.
Abnehmen kann nur Timo; Stimmen brauchen eine Freigabe der sprechenden Person.

### Stimmen (AU2)

Zielstimmen für Stimmumwandlung und Sprachausgabe. Die Werkzeuge laufen als eigene Prozesse auf der GPU; vorher wird
gewartet, bis die GPU frei ist (Sperre `/tmp/knetomati_gpu.lock`, ComfyUI, fremde Prozesse) – höchstens `warten_s`
Sekunden (Standard 120), dann kommt eine Meldung. Niemandem wird die GPU weggenommen.

- `ton_stimmen(projekt)` – Zielstimmen (Projekt + global) mit `ref`, `art` (`person` | `synthetisch`), `verwendbar`,
  `grund`, Beschreibung; dazu Werkzeugstatus, GPU-Zustand und die Umwandlungs-Regler mit Erklärung.
- `ton_stimme_erfinden(projekt, name, beschreibung, probetext?, global?, sprache?)` – neue **synthetische** Stimme per
  Qwen3-TTS VoiceDesign („rauer älterer Hafenarbeiter, tiefe Stimme“). Keine echten Personen nachbauen. Stimmen echter
  Personen legt nur Timo in der App an – mit Einwilligung (wer, wann, wofür).
- `ton_umwandeln(projekt, ton, stimme, version?, diffusion_steps?, cfg_rate?, tonhoehe_hs?)` – Seed-VC: Timos Aufnahme
  bekommt die Klangfarbe der Zielstimme → neue Version (`quelle: "umwandlung"`, `basis` = Original, das erhalten bleibt).
  `diffusion_steps` 4–60 (Standard 25; 10 zum Probehören), `cfg_rate` 0–1 (Nähe zur Zielstimme, 0,7),
  `tonhoehe_hs` −12…12 (danach, Klangfarbe bleibt).
- `ton_sprechen(projekt, stimme, line_id? | ton? | text?, sprache?, angleichen?)` – Qwen3-TTS spricht eine Zeile ohne
  Aufnahme mit einer **synthetischen** Stimme → neue Version (`quelle: "tts"`); `angleichen` (Standard) gleicht per
  Seed-VC an die Referenz an, damit alle Zeilen einer Figur gleich klingen.

Gesperrte Stimmen (Einwilligung fehlt oder widerrufen, Seed-VC-Beispielstimmen) werden mit Grund abgelehnt. Fehlt ein
Werkzeug, kommt eine Meldung mit dem Hinweis, wo der Pfad eingestellt wird.

### Geräusche erzeugen und Ton an 3D-Clips (AU3)

- `ton_erzeugen(projekt, prompt, beschreibung?, name?, ton?, auftrag?, dauer_s?, varianten?, varianten_nr?, seed?, steps?,
  klasse?, art?, gruppe?, aktion?, bezug?, warten_s?)` – Stable Audio 3 Small SFX über ComfyUI. `prompt` auf **Englisch**
  (das Modell versteht nur Englisch), `beschreibung` ist Timos deutscher Wunsch (fehlt `prompt`, wird grob über eine
  Wortliste übersetzt – besser selbst einen guten englischen Prompt schreiben). Ohne `ton` entsteht ein neues Ton-Objekt
  (art `sfx`, Lautheit `sfx_kurz`); mit `ton` bzw. `auftrag` (Ton-Auftrag, geht danach auf „abnahme“) kommen weitere
  Varianten dazu, `varianten_nr=[2]` erzeugt Variante 2 neu. Standard: 3 Varianten à 3 s (0,5–20 s, 1–5 Varianten),
  Seeds `seed`, `seed+1` … Jede Variante wird eine **Version** mit `variante` (= `{nr}` im Spielpfad),
  `quelle: "stable_audio_3_small_sfx"`, `erzeugung {prompt, seed, dauer_s, steps, …}` und `lizenz` (Stability AI
  Community License; Text-Encoder T5Gemma unter den Gemma-Bedingungen). Gemessen wird wie immer (kurze SFX: Spitze −6 bis
  −3 dBFS, True Peak ≤ −1 dBTP); angleichen nur mit `ton_bearbeiten` (`lautstaerke_db`), nie automatisch.
  Läuft ComfyUI schon (Port 8188), geht der Graph in deren Warteschlange; sonst startet ComfyUI wie beim Kneten und wird
  danach beendet. Die GPU-Sperre wird beachtet (höchstens `warten_s` warten).
- `ton_an_clip(projekt, bereich, modell, version?, ton?, clip?, zeit_s?, zustand?, knoten?, art?, loop_id?, id?,
  ereignisse?, entfernen?, nur_pruefen?)` – schreibt bzw. prüft `beilagen/ton.json` (format 1) einer 3D-Version:
  Mit `ton` wird ein Ereignis gebaut (`dateien` = Lieferpfade aller Varianten des Tons), gleiche `id` ersetzt,
  `art` `einmal|start|stop` (Schleifen bekommen eine `loop_id`), `zustand` statt `clip`/`zeit_s` für Dauerbetrieb.
  Rückgabe mit Formatfehlern (dann wird nicht geschrieben) und Warnungen gegen das Modell (Clip, Zeit im Clip, Knoten).
- `ton_sprechen` mit `rolle` oder `line_ids` (+ `nur_ohne_ton`) spricht einen **Stapel**: Qwen3-TTS lädt das Modell nur
  einmal, danach gleicht Seed-VC jede Zeile an. Zeilen gibt es je Sprache: gleiche `line_id` auf `de` und `en` ist erlaubt
  (Ton-ID der englischen Zeile: `<line_id>_en`).

Ablauf für einen Ton-Auftrag „Geräusch“: Auftrag lesen → englischen Prompt formulieren → `ton_erzeugen(auftrag=…)` →
`ton_ansehen` je Variante (Spitze/True Peak prüfen, ggf. `ton_bearbeiten` mit `lautstaerke_db`) → Timo hört und nimmt ab.


## Rezeptbuch und Bauplan (WB1)

**Vor jedem neuen Modell:** `rezepte_suchen(text, art)` → `rezept_holen(id, projekt)`. Das Rezept nennt die Bausteine,
Dreiecksbudgets und Tipps; `vorlage` ist ein lauffähiges Bauskript (nur Bausteine), das headless und nur auf der CPU
läuft: `blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]` (in `aufruf_lokal` steht
die Zeile mit dem Bausteine-Pfad). Die letzte Ausgabezeile `ERGEBNIS {dateien, budgets, im_budget}` zeigt Dreiecke je
Datei. Vorlage in den eigenen Skriptordner kopieren und anpassen. `luecke: true` heißt: dafür gibt es noch keinen
Baustein (z. B. Figuren) – die Tipps beschreiben die bisherigen Wege.

**Beim Ablegen:** `versionen.manifest_schreiben` legt den Bauplan automatisch an, wenn der Ablage-Weg die Skripte kennt:
Skripte aus `parameter.erzeuger`/`werkzeug`/`skript`, `skripte[]` und das laufende eigene Skript (z. B. `ablegen.py`).
Sonst ausdrücklich `bauplan_ablegen(projekt, bereich, modell, version, dateien, aufruf, notiz, parameter, rezept)` –
`rezept` = id des genutzten Rezepts, dann erscheint die Version nach der Abnahme automatisch als Vorbild. Die Prüfliste
zeigt „Bauplan“ (fehlt = Hinweis, geänderte Kopie = rot). Ein Bauplan wird nur ergänzt, nie überschrieben; abgenommene
Versionen bekommen einen fehlenden Bauplan einmal nachgetragen.

**Nach der Abnahme:** gelungene Bauweise mit `rezept_vorbild` eintragen; eine neue, allgemeine Bauweise mit
`rezept_anlegen` vorschlagen (ohne Projekt- oder Ortsnamen; Timo gibt in der App unter 🧠 Wissen → Rezepte frei).
Import und Export von Rezepten (`.knetrezept`) macht nur Timo in der App.
