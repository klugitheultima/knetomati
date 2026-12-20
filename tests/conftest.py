import sys
from pathlib import Path

import pytest

PROG = Path(__file__).resolve().parent.parent
if str(PROG) not in sys.path:
    sys.path.insert(0, str(PROG))


@pytest.fixture(autouse=True)
def werkstatt_tmp(tmp_path, monkeypatch):
    """Jede Prüfung bekommt eine leere Werkstatt; echte Daten bleiben unberührt."""
    w = tmp_path / "werkstatt"
    w.mkdir()
    monkeypatch.setenv("KNETOMATI_WERKSTATT", str(w))
    return w
