"""Diktat: Mikrofon (sounddevice, 16 kHz mono) -> faster-whisper „small“ (CPU, int8, Deutsch)."""
from __future__ import annotations

import os
import threading
from pathlib import Path


class Diktat:
    def __init__(self, werkstatt: Path | None = None):
        if werkstatt is not None:
            os.environ.setdefault("HF_HOME", str(Path(werkstatt) / "cache" / "hf"))
        self._modell = None
        self._strom = None
        self._teile: list = []
        self._sperre = threading.Lock()

    def verfuegbar(self) -> tuple[bool, str]:
        try:
            import sounddevice as sd
        except Exception as e:  # PortAudio fehlt o. ä.
            return False, f"sounddevice nicht nutzbar: {e}"
        try:
            import faster_whisper  # noqa: F401
        except Exception as e:
            return False, f"faster-whisper fehlt: {e}"
        try:
            if not any(d.get("max_input_channels", 0) > 0 for d in sd.query_devices()):
                return False, "Kein Mikrofon gefunden."
        except Exception as e:
            return False, f"Audiogeräte nicht lesbar: {e}"
        return True, "bereit"

    def modell_laden(self) -> None:
        """Lädt das Whisper-Modell einmal: zuerst nur aus dem lokalen Speicher (keine Anfrage ins Netz), nur wenn es
        dort fehlt, einmalig herunterladen (nach HF_HOME)."""
        with self._sperre:
            if self._modell is None:
                from faster_whisper import WhisperModel
                try:
                    self._modell = WhisperModel("small", device="cpu", compute_type="int8", local_files_only=True)
                except Exception:  # noqa: BLE001 – noch nicht heruntergeladen
                    self._modell = WhisperModel("small", device="cpu", compute_type="int8")

    def start(self) -> None:
        ok, grund = self.verfuegbar()
        if not ok:
            raise RuntimeError(grund)
        import sounddevice as sd
        if self._strom is not None:          # alte Aufnahme nie offen liegen lassen (Mikrofon „hängt“ sonst)
            try:
                self._strom.stop()
                self._strom.close()
            except Exception:  # noqa: BLE001
                pass
            self._strom = None
        self._teile = []

        def _cb(daten, frames, zeit, status):
            self._teile.append(daten.copy())

        self._strom = sd.InputStream(samplerate=16000, channels=1, dtype="float32", callback=_cb)
        self._strom.start()

    def stop(self) -> str:
        if self._strom is None:
            return ""
        self._strom.stop()
        self._strom.close()
        self._strom = None
        if not self._teile:
            return ""
        import numpy as np
        audio = np.concatenate(self._teile)[:, 0]
        self._teile = []
        if len(audio) < 16000 * 0.3:
            return ""
        self.modell_laden()
        segmente, _ = self._modell.transcribe(audio, language="de", vad_filter=True)
        return " ".join(s.text.strip() for s in segmente).strip()
