# Fremde Komponenten und ihre Lizenzen

Knet-O-MatI verwendet die folgenden Fremdkomponenten. Die Lizenztexte liegen bei den jeweiligen Projekten.

- **three.js** (MIT): 3D-Anzeige in der Oberfläche; liegt im Repo unter `app/ansicht3d/web/vendor/` (Lizenztext dort als `LICENSE`).
- **PySide6 / Qt** (LGPLv3): grafische Oberfläche; wird über pip bezogen und nicht verändert.
- **Pillow** (MIT-CMU): Bildverarbeitung in Python.
- **numpy** (BSD-3-Clause): Zahlenverarbeitung in Python.
- **faster-whisper** (MIT): Spracherkennung für das Diktat, läuft lokal auf dem Rechner.
- **sounddevice** (MIT): Audioaufnahme für das Diktat.
- **ComfyUI** (GPL-3.0): Bild-zu-3D-Erzeugung; läuft als separater Prozess und wird nicht mitgeliefert.
- **Blender** (GPL): Nachbearbeitung der 3D-Modelle; läuft als separater Prozess und wird nicht mitgeliefert.
- **TRELLIS.2** (MIT): Modell für die Bild-zu-3D-Erzeugung; wird nicht mit dem Programm verteilt.
- **DINOv3** (Meta DINOv3 License): Bildmodell; wird nicht mitgeliefert, beim Herunterladen muss der Nutzer der Lizenz zustimmen. Die Lizenz verbietet u. a. militärische Nutzung.
- **BiRefNet** (MIT): Freistellung von Bildvorlagen; wird nicht mitgeliefert.
- **DejaVu Fonts** (Bitstream Vera / DejaVu License, frei): Schrift für Schilder und Beschriftungen; wird aus der Systeminstallation gelesen (Paket fonts-dejavu-core), nicht mitgeliefert, und nur gerastert in Texturen übernommen.
