"""Bildwerkzeuge der Werkstatt ohne eigene Oberfläche: Helligkeit/Kontrast/Sättigung und der Freistell-Ablauf.

Die Anpassung folgt Cut-O-Mat (core/services/image_adjust.py), hier mit QImage und Sättigung.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance
from PySide6.QtGui import QImage

from core.motoren import gpu


# ---------------------------------------------------------------- QImage <-> Pillow
def qimage_zu_pil(img: QImage) -> Image.Image:
    q = img.convertToFormat(QImage.Format_RGBA8888)
    w, h, bpl = q.width(), q.height(), q.bytesPerLine()
    a = np.frombuffer(q.constBits(), dtype=np.uint8, count=bpl * h).reshape(h, bpl)[:, : w * 4].reshape(h, w, 4).copy()
    return Image.fromarray(a, "RGBA")


def pil_zu_qimage(img: Image.Image) -> QImage:
    img = img.convert("RGBA")
    w, h = img.size
    q = QImage(img.tobytes("raw", "RGBA"), w, h, w * 4, QImage.Format_RGBA8888).copy()
    return q.convertToFormat(QImage.Format_ARGB32)


def ist_neutral(hell: int, kontrast: int, saettigung: int) -> bool:
    return hell == 0 and kontrast == 0 and saettigung == 0


def anpassen(img: QImage, hell: int = 0, kontrast: int = 0, saettigung: int = 0) -> QImage:
    """Helligkeit, Kontrast, Sättigung je -100 … +100 (0 = unverändert). Die Durchsichtigkeit bleibt erhalten."""
    if ist_neutral(hell, kontrast, saettigung):
        return img.copy()
    pil = qimage_zu_pil(img)
    r, g, b, a = pil.split()
    rgb = Image.merge("RGB", (r, g, b))
    if hell:
        rgb = ImageEnhance.Brightness(rgb).enhance(max(0.0, 1.0 + hell / 100.0))
    if kontrast:
        rgb = ImageEnhance.Contrast(rgb).enhance(max(0.0, 1.0 + kontrast / 100.0))
    if saettigung:
        rgb = ImageEnhance.Color(rgb).enhance(max(0.0, 1.0 + saettigung / 100.0))
    r2, g2, b2 = rgb.split()
    return pil_zu_qimage(Image.merge("RGBA", (r2, g2, b2, a)))


# ---------------------------------------------------------------- Freistellen
class FreistellFehler(RuntimeError):
    """Freistellen nicht möglich – Text ist für den Nutzer gedacht."""


def freistellen_ablauf(ws, ein: Path, aus: Path, status=lambda text: None) -> Path:
    """Entfernt den Hintergrund über die ComfyUI-Instanz der Warteschlange (nie ein zweiter Prozess).

    Läuft im Hintergrund-Thread. ``status(text)`` meldet Schritte. Startet ComfyUI bei Bedarf und beendet es danach
    wieder, wenn wir es gestartet haben und kein Kneten-Auftrag wartet (GPU wieder frei).
    """
    comfy = getattr(ws, "comfy", None) if ws is not None else None
    if comfy is None:
        raise FreistellFehler("Der KI-Motor ist nicht verfügbar (Warteschlange fehlt).")
    aktiv = [j for j in ws.liste() if j.get("status") in ("laeuft", "wartet_gpu")]
    if aktiv:
        raise FreistellFehler("Gerade läuft ein Kneten-Auftrag und braucht die Grafikkarte. "
                              "Bitte warte, bis er fertig ist, und versuch es dann noch einmal.")
    selbst_gestartet = False
    if not comfy.laeuft():
        fremd = gpu.fremde_prozesse([], 2048)
        if fremd:
            namen = ", ".join(f"{p['name'].rsplit('/', 1)[-1]} ({p['mb']} MB)" for p in fremd)
            raise FreistellFehler(f"Die Grafikkarte ist gerade belegt durch: {namen}. "
                                  "Bitte beende das zuerst oder warte – dann klappt das Freistellen.")
        status("KI-Motor startet …")
        comfy.starten()
        selbst_gestartet = True
    try:
        status("Hintergrund wird entfernt …")
        comfy.freistellen(ein, aus)
    finally:
        status("Fertig – der KI-Motor räumt auf und gibt die Grafikkarte frei …")
        try:
            comfy.freigeben()
        finally:
            noch_arbeit = any(j.get("status") in ("wartend", "laeuft", "wartet_gpu") for j in ws.liste())
            if selbst_gestartet and not noch_arbeit:
                comfy.stoppen()
    aus = Path(aus)
    if not aus.is_file():
        raise FreistellFehler("Der KI-Motor hat kein Ergebnis geliefert.")
    return aus
