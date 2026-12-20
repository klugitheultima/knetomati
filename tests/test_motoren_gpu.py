"""Echter GPU-Lauf – nur auf Anforderung: python -m pytest -q tests/test_motoren_gpu.py -m gpu"""
import os
import time
from pathlib import Path

import pytest

from core.motoren import blender, gpu
from core.motoren.comfyui import ComfyUI

pytestmark = [pytest.mark.gpu, pytest.mark.skipif(not os.environ.get("KNETOMATI_GPU_TESTS"), reason="nur auf Anforderung: KNETOMATI_GPU_TESTS=1")]
KIW = Path(os.environ.get("KIW", ""))
BILD = KIW / "dl" / "eingabe" / "viking_wolf_rune_axe.png"


@pytest.mark.skipif(not BILD.is_file(), reason="Testbild fehlt")
def test_axt_512_komplett():
    ziel = KIW / "daten" / "_test"
    ziel.mkdir(parents=True, exist_ok=True)
    c = ComfyUI(KIW)
    try:
        c.starten()
        erg = c.bild_zu_3d(BILD, ziel / "axt_roh.glb", aufloesung=512)
        assert Path(erg["datei"]).is_file()
        r = blender.reduzieren(ziel / "axt_roh.glb", ziel / "axt_8k.glb", 8000)
        assert r["dreiecke"] <= 8000
        a = blender.anpassen(ziel / "axt_8k.glb", ziel / "axt_09.glb",
                             [{"was": "laenge", "wert": 0.9, "einheit": "m", "art": "genau"}])
        assert a["alle_ok"]
        assert max(blender.messen(ziel / "axt_09.glb")["masse_m"][0::2]) == pytest.approx(0.9, rel=0.02)
        assert len(blender.vorschau(ziel / "axt_09.glb", ziel / "axt_vorschau")) == 2
    finally:
        c.stoppen()
    assert not c.laeuft()
    time.sleep(3)
    assert gpu.status()["belegt_mb"] < 3500
