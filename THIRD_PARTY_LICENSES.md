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
- **SciPy** (BSD-3-Clause): Filter und Signalverarbeitung für Audio; wird über pip bezogen.
- **python-soundfile** (BSD-3-Clause): Audiodateien lesen und schreiben; das pip-Paket bringt **libsndfile** (LGPL-2.1-or-later) als unveränderte, dynamisch geladene Bibliothek mit.
- **pyloudnorm** (MIT): Lautheitsmessung nach ITU-R BS.1770 / EBU R128.
- **DeepFilterNet** `deep-filter` (MIT oder Apache-2.0): Entrauschen von Aufnahmen; offizielles Release-Programm, läuft als separater Prozess und wird nicht mitgeliefert.
- **Seed-VC** (GPL-3.0, Code und Gewichte): Stimmumwandlung; läuft als separater Prozess in eigener Umgebung und wird nicht mitgeliefert. Lädt zusätzlich Whisper-small (MIT), BigVGAN (MIT) und CAMPPlus (Apache-2.0).
- **Qwen3-TTS** (Apache-2.0, Code und Gewichte): Sprachausgabe mit beschriebenen, synthetischen Stimmen (VoiceDesign); läuft als separater Prozess in eigener Umgebung und wird nicht mitgeliefert.
- **Stable Audio 3 Small SFX** (Modell, nicht im Repo; Stability AI Community License): Erzeugung von Geräuschen aus Text; läuft in ComfyUI als separatem Prozess und wird nicht mitgeliefert. Kommerzielle Nutzung erfordert eine Registrierung bei Stability AI (kostenlos bis 1 Mio. USD Jahresumsatz, darüber Enterprise-Lizenz). Bezogen als ComfyUI-Repack (Hugging Face `Comfy-Org/stable-audio-3`) samt Text-Encoder T5Gemma (Google; Gemma-Nutzungsbedingungen beachten).
