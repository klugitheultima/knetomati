# So funktioniert das Rezeptbuch

Ein **Rezept** ist eine erprobte Bauweise für eine Modellart (Baum, Gebäude, Fahrzeug, Kiste …), damit die
Modellbau-KI nicht bei null anfängt. Jedes Rezept ist ein eigener Ordner – wie ein Skill:
`rezept.json` (Titel, Art, Schlagwörter, Beschreibung, Bausteine, Dreiecksbudgets, Parameter, Tipps, Version, Autor,
Lizenz), eine kurze `README.md`, eine lauffähige `vorlage.py` (nutzt nur die Bausteine aus `werkzeuge/blender/`) und
optional Vorschaubilder in `vorschau/`.

Eine Vorlage läuft headless, nur auf der CPU:
`blender -b --factory-startup --python vorlage.py -- <ausgabeordner> [parameter.json]`.
Die letzte Ausgabezeile `ERGEBNIS {…}` meldet die Dreiecke je Datei und ob das Budget passt.

Rezepte liegen an drei Orten; bei gleicher id gilt **Projekt vor Werkstatt vor mitgeliefert**: hier im Programm
(allgemein, ohne Projektdaten), in der Werkstatt (`daten/rezepte/`, eigene und importierte) und im Projekt
(`rezepte/`, dazu die Vorbilder – gelungene, abgenommene Versionen mit ihrem Bauplan `erzeuger/`).

In der App unter **🧠 Wissen → Rezepte**: Art wählen, Rezept ansehen, Vorbilder und Skript anschauen, Rezepte als
`.knetrezept` exportieren und importieren. Fremder Code wird nie ausgeführt: Importierte Rezepte und Vorschläge der KI
sind erst nach Timos Freigabe für die KI nutzbar. Die KI fragt über MCP `rezepte_suchen` und `rezept_holen`; neue
Rezepte schlägt sie mit `rezept_anlegen` vor.
