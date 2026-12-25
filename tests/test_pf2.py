"""PF2: Aufträge-Lesespeicher (Entscheiden schneller), Chat-Blasen in der schmalen Leiste (Umbruch, Kopieren ohne
Umbruchhilfen), aufgelöstes LOD0-Budget im MCP-Werkzeug ``zustaende_pruefen``, Begehbares in der Grundriss-Draufsicht
und ein scrollbares Vorschaupanel in „Entscheiden“. Offscreen, nur neutrale Demodaten."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from tests.test_gui import _auswahl, fenster, warte, ws  # noqa: F401

PROG = Path(__file__).resolve().parents[1]
ZWSP = "\u200b"


# ---------------------------------------------------------------------------------------------- 1) Aufträge-Speicher
def _projekt_mit_auftraegen(n=3):
    from core.dienste import auftraege, projekte
    pid = projekte.anlegen("Speicher", "godot")["id"]
    b = projekte.bereich_anlegen(pid, "tests")
    ids = [auftraege.anlegen(pid, {"titel": f"Teil {i}", "bereich": b, "modell": f"teil_{i}"})["id"] for i in range(n)]
    return pid, b, ids


def test_auftraege_liste_gemerkt_bis_sich_eine_datei_aendert():
    from core.dienste import auftraege
    pid, b, ids = _projekt_mit_auftraegen()
    erst = auftraege.liste(pid)
    wurzel = str(auftraege._dir(pid))
    vorher = dict(auftraege._SPEICHER[wurzel])
    zweit = auftraege.liste(pid)
    assert zweit == erst and all(auftraege._SPEICHER[wurzel][k] is vorher[k] for k in vorher)   # nichts neu gelesen
    # Aufrufer bekommen Kopien: Ändern schadet dem Speicher nicht
    zweit[0]["titel"] = "verbogen"
    zweit[0].setdefault("verlauf", []).append({"x": 1})
    assert auftraege.liste(pid)[0]["titel"] == "Teil 0"
    assert auftraege.des_modells(pid, b, "teil_0")[0] is not auftraege.des_modells(pid, b, "teil_0")[0]
    # Änderung über den Dienst: nur dieser Eintrag wird neu gelesen
    auftraege.status_setzen(pid, ids[1], "freigegeben")
    neu = auftraege.liste(pid)
    assert [a["status"] for a in neu] == ["eingang", "freigegeben", "eingang"]
    assert auftraege.liste(pid, "freigegeben")[0]["id"] == ids[1]
    nachher = auftraege._SPEICHER[wurzel]
    namen = sorted(nachher)
    assert nachher[namen[0]] is vorher[namen[0]] and nachher[namen[1]] is not vorher[namen[1]]
    # Änderung von außen (gleiche Größe, andere mtime) und neuer/gelöschter Auftrag
    pfad = auftraege._finde(pid, ids[2]) / "auftrag.json"
    d = json.loads(pfad.read_text(encoding="utf-8"))
    d["titel"] = "Teil X"
    pfad.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    st = pfad.stat()
    os.utime(pfad, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))
    assert auftraege.liste(pid)[2]["titel"] == "Teil X"
    auftraege.anlegen(pid, {"titel": "Neu", "bereich": b, "modell": "teil_0"})
    assert len(auftraege.liste(pid)) == 4 and len(auftraege.des_modells(pid, b, "teil_0")) == 2
    import shutil
    shutil.rmtree(auftraege._finde(pid, ids[0]))
    rest = [a["id"] for a in auftraege.liste(pid)]
    assert ids[0] not in rest and len(rest) == 3


def test_auftraege_fuehrender_und_auftrag_der_version_aus_dem_speicher():
    from core.dienste import auftraege
    pid, b, ids = _projekt_mit_auftraegen(2)
    a = auftraege.fuehrender(pid, b, "teil_1")
    assert a["id"] == ids[1]
    a["status"] = "verworfen"                                  # Kopie: der Speicher bleibt unberührt
    assert auftraege.fuehrender(pid, b, "teil_1")["status"] == "eingang"
    auftraege.hinweis_anhaengen(pid, ids[1], "Lieferung teil_1_v3")
    assert auftraege.auftrag_der_version(pid, "teil_1", 3) == ids[1]


def test_entscheiden_liest_auftraege_nicht_mehr_je_karte(fenster, ws):
    """Entscheiden fragt je Karte mehrfach nach dem Auftrag; die Dateien werden dabei nur einmal gelesen."""
    from core.dienste import auftraege
    pid, b, m, n, vd = _auswahl(fenster, ws)
    auftraege.anlegen(pid, {"titel": "Axt", "bereich": b, "modell": m})
    fenster.zeige("abnahme")
    warte(sek=0.2)
    gelesen = []
    echt = Path.read_text

    def zaehlen(self, *a, **k):
        if self.name == "auftrag.json":
            gelesen.append(self)
        return echt(self, *a, **k)

    import unittest.mock as um
    with um.patch.object(Path, "read_text", zaehlen):
        for _ in range(3):
            fenster.seiten["abnahme"].neu()
    assert gelesen == []                                       # alles aus dem Speicher (nichts geändert)


# ---------------------------------------------------------------------------------------------- 2/3) Chat-Blasen
def test_umbrechbar_bricht_lange_woerter_urls_und_pfade():
    from app.ui.chat import ohne_umbruchhilfen, umbrechbar
    for t in ("kurz und gut", "Rahmen_Hinten_Links_Oben_Strebe_001", "https://example.org/a/b?x=1&y_z=2#teil",
              "C:\\Ordner\\Unterordner\\datei.glb", "EinSehrLangesWortOhneJedenTrennerDasNieAufhoert123",
              "Ölpumpe 🧊🧊🧊🧊🧊🧊🧊🧊🧊🧊🧊🧊🧊🧊🧊🧊🧊🧊🧊🧊"):
        u = umbrechbar(t)
        assert ohne_umbruchhilfen(u) == t
        for stueck in u.replace(ZWSP, " ").split():
            if stueck.isalnum():
                assert len(stueck) <= 12, (t, stueck)
    assert umbrechbar("kurz") == "kurz"
    assert ZWSP in umbrechbar("EinSehrLangesWortOhneJedenTrenner")


def test_blasentext_kopiert_ohne_umbruchhilfen():
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication
    from app.ui.chat import BlasenText, umbrechbar
    assert QApplication.instance() is not None
    roh = "Pfad: werkstatt/daten/projekte/beispiel/sehr_langer_dateiname_ohne_ende.glb fertig"
    t = BlasenText(umbrechbar(roh), roh)
    t.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
    t.show()
    assert ZWSP in t.text()
    t.setSelection(0, len(t.text()))
    assert ZWSP in t.selectedText() and t.markiert() == roh
    cb = QGuiApplication.clipboard()
    cb.setText("leer")
    t.setFocus()
    QTest.keyClick(t, Qt.Key_C, Qt.ControlModifier)          # Strg+C über den eigenen Copy-Handler
    assert cb.text() == roh
    t.setSelection(6, 20)
    t.kopieren()
    assert ZWSP not in cb.text() and cb.text() and cb.text() in roh
    t.kopieren(ganz=True)                                     # „Ganze Nachricht kopieren“: der Originaltext
    assert cb.text() == roh
    t._auswahl_saeubern()                                     # X11-Auswahl (nur wo es sie gibt)
    if cb.supportsSelection():
        from PySide6.QtGui import QClipboard
        assert ZWSP not in cb.text(QClipboard.Selection)
    t.deleteLater()


@pytest.mark.parametrize("breite", [240, 300, 520])
def test_blasen_passen_in_die_leiste(fenster, ws, breite):
    from core.dienste import chat
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QWidget
    pid, b, m, n, vd = _auswahl(fenster, ws)
    bez = {"bereich": b, "modell": m, "version": n}
    for von, t in (("ki", "Pfad: werkstatt/daten/projekte/beispiel/bereiche/tests/modelle/axt/versionen/v12/vorschau/"
                          "zustand_oeffnen_ende_kamera_links.png fertig."),
                   ("timo", "Siehe https://example.org/irgendwas/sehr/lang?parameter=wert&noch_ein_parameter=wert_lang#a"),
                   ("ki", "Knoten DasIstEinSehrLangesWortOhneTrennzeichenDasNieAufhoertUndImmerWeitergeht123456789 ok"),
                   ("planer", "C:\\Users\\Beispiel\\Dokumente\\Modelle\\SehrLangerOrdnername\\datei_mit_langem_namen.glb")):
        chat.schreiben(pid, von, t, name="Eine Sitzung mit einem wirklich sehr langen Absendernamen", bezug=bez,
                       arten=["oberflaeche", "detailgrad"] if von == "timo" else None)
    fenster.zeige("ansicht")
    leiste = fenster.chat_leiste
    leiste.oeffnen(True)
    leiste.breite_setzen(breite)
    fenster.chat_pruefen()
    warte(sek=0.4)
    v = leiste.panel.verlauf
    assert len(v.blasen) == 4
    vb = v.viewport().width()
    assert v.widget().width() <= vb + 1                                     # Inhalt nicht breiter als der Sichtbereich
    for bl in v.blasen:
        for w in [bl] + [k for k in bl.findChildren(QWidget) if k.isVisible()]:
            rechts = w.mapTo(v.viewport(), QPoint(w.width(), 0)).x()
            assert rechts <= vb + 1, (breite, type(w).__name__, w.objectName(), rechts, vb)


def test_lange_namen_werden_beim_zeichnen_gekuerzt():
    from app.ui.chat import _KurzKnopf, _KurzLabel
    lang = "Eine Sitzung mit einem wirklich sehr langen Absendernamen"
    n = _KurzLabel(lang, "fett")
    assert n.text() == lang and n.toolTip() == lang                          # Text bleibt, nur die Anzeige kürzt
    assert n.minimumSizeHint().width() <= 48 < n.sizeHint().width()
    k = _KurzKnopf("🧊 modell_mit_einem_sehr_langen_namen v12")
    assert k.minimumSizeHint().width() <= 48 < k.sizeHint().width()
    n.resize(60, 20)
    k.resize(60, 30)
    n.grab()
    k.grab()                                                                 # zeichnet gekürzt ohne Fehler


# ---------------------------------------------------------------------------------------------- 4) MCP zustaende_pruefen
def test_mcp_kennzeichen_bekommt_aufgeloestes_lod0_budget():
    import mcp_server
    from core.dienste import auftraege, kennzeichen, projekte
    from tests import demo_glb
    from tests.test_kennzeichen import _projekt_mit_regeln
    kennzeichen.regeln_setzen(None)
    try:
        pid = _projekt_mit_regeln()
        b = projekte.bereich_anlegen(pid, "anlagen")
        m = projekte.modell_anlegen(pid, b, "Anlage")
        n, vd = projekte.neue_version(pid, b, m)
        demo_glb.kennzeichenmodell(vd / "modell.glb")
        a = auftraege.anlegen(pid, {"titel": "Anlage", "bereich": b, "modell": m, "max_dreiecke": 30})

        def rufen(**kw):
            r = mcp_server.call_tool("zustaende_pruefen", {"projekt": pid, "bereich": b, "modell": m, **kw})
            assert not r.get("isError"), r
            return json.loads(r["content"][0]["text"])

        d = rufen()                                         # ohne Angabe beim Aufruf: Budget aus dem Auftrag
        assert d["budget"]["je_stufe"]["lod0"] == 30
        kp = d["kennzeichen_pruefung"][0]
        assert kp["ok"] is False and "Laden 36/30 (zu viel)" in kp["text"]
        auftraege.aendern(pid, a["id"], max_dreiecke_zustaende={"laden": 40, "oben": 40})
        assert rufen()["kennzeichen_pruefung"][0]["ok"] is True           # je Zustand wie in der Prüfliste
        assert rufen(budget={"lod0": 100})["budget"]["je_stufe"]["lod0"] == 100
    finally:
        kennzeichen.regeln_setzen(None)


# ---------------------------------------------------------------------------------------------- 5) Draufsicht
def _farbanteil(png: bytes, farbe: str, tol: int = 18) -> int:
    from PIL import Image
    import numpy as np
    a = np.asarray(Image.open(io.BytesIO(png)).convert("RGB")).astype(int)
    z = np.array([int(farbe[i:i + 2], 16) for i in (1, 3, 5)])
    return int((np.abs(a - z).max(-1) <= tol).sum())


def test_draufsicht_zeigt_buehnen_leitern_perches_und_marker(tmp_path):
    from core.dienste import grundriss as gr
    from tests.test_pw1 import _anlage, _anlage_plan
    d = _anlage_plan()
    erg = gr.pruefen(_anlage(tmp_path / "a.glb"), d)
    png = gr.draufsicht(d, erg, tmp_path / "g.png")
    assert (tmp_path / "g.png").read_bytes() == png
    for art in ("buehne", "leiter", "perch", "marker"):
        assert _farbanteil(png, gr.FARBEN_PNG[art]) > 30, art
    ohne = {k: v for k, v in d.items() if k not in ("buehne", "ladders", "perches", "marker")}
    leer = gr.draufsicht(ohne)
    assert all(_farbanteil(leer, gr.FARBEN_PNG[a]) < 5 for a in ("buehne", "perch", "marker"))
    # Fehler rot: Perch neben dem Podest ohne Boden
    d2 = _anlage_plan()
    d2["perches"][0]["pos"] = [3.0, 1.0]
    d2["ladders"][0]["stops"][1]["pos"] = [3.0, 1.0]
    erg2 = gr.pruefen(_anlage(tmp_path / "a.glb"), d2)
    rot = gr.draufsicht(d2, erg2)
    assert _farbanteil(rot, gr.FARBEN["fehler"]) > _farbanteil(png, gr.FARBEN["fehler"]) + 30


def test_draufsicht_geschossfeld_und_offene_anlage():
    from core.dienste import grundriss as gr
    from tests.test_pw1 import _anlage_plan
    assert gr._feld_bei([0.0, 3.0], 3.0) == 1 and gr._feld_bei([0.0, 3.0], 2.0) == 0 and gr._feld_bei([0.0], -1) == 0
    d = _anlage_plan(geschosse=[])                       # offene Anlage ohne Geschosse: ein Feld nur mit Begehbarem
    png = gr.draufsicht(d)
    assert _farbanteil(png, gr.FARBEN_PNG["buehne"]) > 30 and _farbanteil(png, gr.FARBEN_PNG["perch"]) > 30
    zwei = _anlage_plan(geschosse=[{"name": "EG", "boden_y": 0.0, "hoehe": 3.0, "waende": []},
                                   {"name": "OG", "boden_y": 3.0, "hoehe": 3.0, "waende": []}])
    from PIL import Image
    import numpy as np
    bild = np.asarray(Image.open(io.BytesIO(gr.draufsicht(zwei))).convert("RGB")).astype(int)
    halb = bild.shape[1] // 2
    z = np.array([int(gr.FARBEN_PNG["buehne"][i:i + 2], 16) for i in (1, 3, 5)])
    treffer = np.abs(bild - z).max(-1) <= 18
    assert treffer[:, halb:].sum() > 30 and treffer[:-40, :halb].sum() < 5   # Podest (3 m) im OG-Feld


# ---------------------------------------------------------------------------------------------- 6) Fensterhöhe
def test_entscheiden_vorschau_scrollt_statt_fenster_zu_erzwingen(fenster, ws):
    from app.zoom import MIN_LOGISCH
    from PySide6.QtCore import QPoint
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    warte(sek=0.2)
    e.beginnen()
    warte(sek=0.3)
    assert e.vorschau.inhalt.isVisibleTo(e)
    e.vorschau.pruefliste.aufklappen(True)
    hoehe = 1368 * 100 // 150                                  # 1368 px sichtbar bei 150 % Zoom = 912 logisch
    assert MIN_LOGISCH[1] <= hoehe
    assert fenster.minimumSizeHint().height() <= MIN_LOGISCH[1]
    assert e.minimumSizeHint().height() < e.vorschau.minimumSizeHint().height()   # Panel zwingt die Seite nicht
    fenster.resize(1184, MIN_LOGISCH[1])
    warte(sek=0.4)
    assert fenster.height() <= MIN_LOGISCH[1] + 2
    s = e.vorschau_scroll
    assert e.vorschau.height() >= e.vorschau.minimumSizeHint().height()
    sb = s.verticalScrollBar()
    sb.setValue(sb.maximum())
    warte(sek=0.1)
    k = e.vorschau.b_3d
    unten = k.mapTo(s.viewport(), QPoint(0, k.height())).y()
    assert unten <= s.viewport().height() + 1                # der letzte Knopf ist erreichbar
    # Viel Platz: kein Scrollen, das Panel füllt die Höhe (großes Bild wächst wie bisher)
    fenster.resize(1500, 1300)
    warte(sek=0.4)
    assert s.verticalScrollBar().maximum() == 0 and e.vorschau.height() >= s.viewport().height()


# ---------------------------------------------------------------------------------------------- Öffentliches Repo
def test_keine_privaten_pfade_in_geaenderten_dateien():
    import re
    for rel in ("core/dienste/auftraege.py", "app/ui/chat.py", "app/ui/deko.py", "app/ui/ansicht_abnahme.py",
                "core/dienste/grundriss.py", "mcp_server.py", "tests/test_pf2.py"):
        t = (PROG / rel).read_text(encoding="utf-8")
        assert "/" + "home/" not in t and "/" + "media/" not in t, rel
        assert not re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", t), rel


# ---------------------------------------------------------------------------------------------- Zusatz: Maßtoleranz
def test_auftrag_speichert_mass_toleranz_mit_markdown_und_parser():
    from core.dienste import auftraege, projekte, versionen
    pid = projekte.anlegen("Toleranz", "godot")["id"]
    a = auftraege.anlegen(pid, {"titel": "Kiste", "mass_toleranz": "5 %",
                                "masse": [{"was": "hoehe", "wert": 2.0, "toleranz": 0.2}, {"was": "breite", "wert": 1.0}]})
    a = auftraege.lade(pid, a["id"])
    assert a["mass_toleranz"] == "5 %" and a["masse"][0]["toleranz"] == 0.2 and "toleranz" not in a["masse"][1]
    assert versionen._toleranz(None, a["mass_toleranz"]) == pytest.approx(0.05)
    assert "- mass_toleranz: 5 %" in auftraege.markdown(pid, a["id"])
    assert auftraege.anlegen(pid, {"titel": "Zahl", "mass_toleranz": 3})["mass_toleranz"] == 3
    assert "mass_toleranz" not in auftraege.anlegen(pid, {"titel": "Ohne", "mass_toleranz": ""})
    assert auftraege.toleranz_normal("0,05") == 0.05 and auftraege.toleranz_normal(" 8 % ") == "8 %"
    # Parser: Vorgaben-Abschnitt und Kopfzeile
    md = "# Lager\n\nmodell: lager\n\n## Was\n\nEin Lager.\n\n## Vorgaben\n\n- max_dreiecke: 900\n- mass_toleranz: 7 %\n"
    assert auftraege._parse_md(md, "x")["mass_toleranz"] == "7 %"
    assert auftraege._parse_md("# T\nmass_toleranz: 0.1\n", "x")["mass_toleranz"] == 0.1
    # MCP-Schema kennt das Feld
    import mcp_server
    schema = next(t for t in mcp_server.TOOLS if t[0] == "auftrag_anlegen")[2]
    assert "mass_toleranz" in schema["properties"]
