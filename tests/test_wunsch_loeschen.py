"""Wünsche (3D-Markierungen) lassen sich löschen, zurückholen und ändern."""
from core.dienste import versionen


def _drei(tmp_path):
    for t in ("eins", "zwei", "drei"):
        versionen.markierung_hinzu(tmp_path, t, [0, 0, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})


def test_loeschen_und_rueckgaengig(tmp_path):
    _drei(tmp_path)
    weg = versionen.markierung_loeschen(tmp_path, 2)
    assert weg["text"] == "zwei"
    assert [m["nr"] for m in versionen.markierungen_lesen(tmp_path)] == [1, 3]
    assert versionen.markierung_loeschen(tmp_path, 2) is None
    assert versionen.markierung_wiederherstellen(tmp_path, weg)
    assert [m["text"] for m in versionen.markierungen_lesen(tmp_path)] == ["eins", "zwei", "drei"]
    assert not versionen.markierung_wiederherstellen(tmp_path, weg)      # nicht doppelt


def test_neue_nummer_nach_loeschen_kollidiert_nicht(tmp_path):
    _drei(tmp_path)
    versionen.markierung_loeschen(tmp_path, 3)
    neu = versionen.markierung_hinzu(tmp_path, "vier", [0, 0, 0], {})
    assert neu["nr"] == 3 or neu["nr"] == 4
    assert len({m["nr"] for m in versionen.markierungen_lesen(tmp_path)}) == 3


def test_aendern(tmp_path):
    _drei(tmp_path)
    assert versionen.markierung_aendern(tmp_path, 1, text="neu", arten=["form"])
    m = versionen.markierungen_lesen(tmp_path)[0]
    assert m["text"] == "neu" and m["arten"] == ["form"]
    assert versionen.markierung_aendern(tmp_path, 1, arten=[])
    assert "arten" not in versionen.markierungen_lesen(tmp_path)[0]
    assert not versionen.markierung_aendern(tmp_path, 99, text="x")


