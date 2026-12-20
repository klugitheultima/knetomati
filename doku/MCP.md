# Knet-O-MatI per MCP

Server: `python mcp_server.py` (stdio). Einrichten: `claude mcp add --scope user knetomati -- <venv>/bin/python <pfad>/programm/mcp_server.py`.
Es gibt **kein** Werkzeug zum Abnehmen; das macht Timo in der App.

## Werkzeuge
| Werkzeug | Zweck |
|---|---|
| `projekte`, `projekt_baum` | Überblick über Projekte, Bereiche, Modelle, Versionen |
| `auftraege`, `auftrag_lesen`, `auftrag_anlegen` | Aufträge lesen / neu anlegen (Status eingang). `auftrag_anlegen` nimmt auch `materialplaetze` (siehe unten) |
| `modell_lesen` | Vorbereitung: Einstellungen, Anweisung, Quellen (absolute Pfade) mit Bild-Markierungen, Versionen mit Manifest und 3D-Markierungen, Vorschau-PNGs; liefert Eingabebild und letzte Vorschau (≤ 1024 px) als Bild |
| `modell_info` | Manifest und GLB-Daten (Dreiecke, Maße in m) einer Version |
| `bild_bearbeitet_ablegen` | bearbeitete Bildfassung als neue Eingabe ablegen (wird aktuelle Eingabe) |
| `auftrag_freigeben` | Status freigegeben, optional Einstellungen/Anweisung setzen; das offene Programm knetet |
| `version_bewerten` | Prüfliste (Budget, Maße, Lizenz) einer Version |
| `markierung_erledigt` | Bild- (ohne `version`) oder 3D-Markierung (mit `version`) abhaken, mit Notiz |
| `kneten` | Schnellweg: Bild + Anweisung → Modell + freigegebener Auftrag (Projekt „Schnelltests“). Optional `qualitaet` (`schnell` = 512, `gut` = 1024, Standard), `max_dreiecke`, `masse` (Liste `{was, wert, wert2, einheit, art}`), `materialplaetze` (Liste, siehe unten); sie gehen über `auftrag_freigeben` in die Einstellungen. Reicht der Grafikspeicher nicht, rechnet das Programm automatisch eine Stufe tiefer (1024 → 512) und vermerkt es im Manifest (`hinweise`, `rueckfall`) |
| `lieferungen` | bereitgestellte Modelle |
| `feedback_liste`, `feedback_holen`, `feedback_status` | Rückmeldungen der Nutzer |

## Materialplätze
`kneten` und `auftrag_anlegen` nehmen `materialplaetze` an, z. B. `["ConcreteDark", "Concrete", "Steel", "Team", "LightWarm"]`. Das steht im Auftrag (`auftrag.json`: `materialplaetze`; `auftrag.md` unter „Vorgaben“: `- materialplaetze: A, B, C`).
Nach dem Kneten (Anpassen, Reduzieren) ordnet das Programm jede Fläche per Farbe einem Platz zu und legt je Platz ein benanntes Material an. Team-Plätze sind umfärbbar markiert (neutrale Blankofarbe). Die Version bleibt ohne Materialien erhalten, wenn dieser Schritt scheitert; die Warnung steht im Manifest (`materialzuordnung.warnungen`). Fehlt das Feld, liest das Programm notfalls „Materialplätze A, B und C.“ aus dem Freitext.
`modell_info` zeigt im Manifest `materialien` und `materialzuordnung` (`anteile`, `nicht_gefunden`, `umfaerbbar`, `warnungen`); `version_bewerten` hat den Punkt „Materialplätze“. Plätze, die das Modell nicht hergibt, lassen sich in der App über „Diese Fläche = …“ nachlernen.

## Empfohlener Ablauf („prüf das Projekt und setz meine Anmerkungen um“)
1. **Vorbereitung lesen:** `projekt_baum`, `auftraege(status=eingang)`, dann `modell_lesen` je Modell. Anweisung, Einstellungen und Markierungen (Bild und 3D) beachten, Bilder ansehen.
2. **Bild ggf. bearbeiten:** Datei außerhalb der Werkstatt erzeugen, mit `bild_bearbeitet_ablegen` (mit Notiz) ablegen. Originale bleiben erhalten.
3. **Freigeben:** `auftrag_freigeben` (ggf. angepasste Einstellungen/Anweisung). Das geöffnete Knet-O-MatI holt den Auftrag ab.
4. **Ergebnis prüfen:** `modell_lesen` / `modell_info` für die neue Version, `version_bewerten` für die Prüfliste.
5. **Markierungen abhaken:** erledigte mit `markierung_erledigt` und kurzer Notiz.
6. **Timo melden:** Ergebnis zusammenfassen und zur Abnahme in der App bitten (Status „abnahme“).
