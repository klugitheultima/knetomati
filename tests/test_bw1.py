"""BW1: Vorbild-Bild zum Wunsch – „📎 Vorbild-Bild“ im Wunschfeld (Markierung, allgemeiner Wunsch, Prüfstand), Ablage
als Kopie unter ``<version>/wunschbilder/vorbild_*``, im Chat als ``vorbilder`` gekennzeichnet, für die KI als
„Vorbild von Timo“ ausgeliefert. Offscreen, nur synthetisch erzeugte Bilder und neutrale Demodaten."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtGui import QColor, QGuiApplication, QImage

from tests.test_gui import _auswahl, fenster, modell_mit_version, png, warte, ws  # noqa: F401


def _bild(pfad: Path, farbe="#30a060", groesse=(120, 90)) -> Path:
    img = QImage(groesse[0], groesse[1], QImage.Format_RGB32)
    img.fill(QColor(farbe))
    assert img.save(str(pfad))
    return pfad


# ---------------------------------------------------------------- Kern: Ablage an der Version
def test_markierung_legt_vorbilder_als_kopie_ab(ws, tmp_path):
    from core.dienste import versionen
    _pid, _b, _m, _n, vd = modell_mit_version(ws)
    a = _bild(tmp_path / "muster.png")
    j = _bild(tmp_path / "foto.jpg", "#a03030")
    w = _bild(tmp_path / "netz.webp", "#3030a0")
    gross = _bild(tmp_path / "gross.png", "#808080", (3000, 1000))
    m = versionen.markierung_hinzu(vd, "So soll es aussehen", None,
                                   vorbilder=[a, j, w, gross, tmp_path / "fehlt.png", tmp_path])
    assert m["vorbilder"] == [f"wunschbilder/vorbild_m{m['nr']}_1.png", f"wunschbilder/vorbild_m{m['nr']}_2.jpg",
                              f"wunschbilder/vorbild_m{m['nr']}_3.png", f"wunschbilder/vorbild_m{m['nr']}_4.png"]
    for rel in m["vorbilder"]:
        assert (vd / rel).is_file()
    assert max(QImage(str(vd / m["vorbilder"][3])).width(), 0) == versionen.VORBILD_KANTE
    assert a.is_file()                                               # Quelle bleibt unberührt
    gelesen = versionen.markierungen_lesen(vd)[0]
    assert gelesen["vorbilder"] == m["vorbilder"]
    # ohne Vorbilder: kein Feld
    assert "vorbilder" not in versionen.markierung_hinzu(vd, "ohne", [0, 1, 0])


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignoriert chmod a-w")
def test_vorbilder_in_geschuetzter_version_erlaubt(ws, tmp_path):
    from core.dienste import versionen, versionsschutz
    _pid, _b, _m, _n, vd = modell_mit_version(ws)
    versionsschutz.schuetzen(vd)
    assert not (vd / "modell.glb").stat().st_mode & stat.S_IWUSR
    m = versionen.markierung_hinzu(vd, "Wie dieses Muster", None, vorbilder=[_bild(tmp_path / "v.png")])
    assert (vd / m["vorbilder"][0]).is_file()
    assert not versionsschutz.ist_datendatei(vd, vd / m["vorbilder"][0])
    assert versionsschutz.pruefen(vd) == []


# ---------------------------------------------------------------- Chat und KI
def test_chat_kennzeichnet_vorbilder(ws, tmp_path):
    from core.dienste import chat, projekte
    pid = projekte.anlegen("P", "godot")["id"]
    foto = _bild(tmp_path / "stelle.png")
    vb = _bild(tmp_path / "muster.jpg", "#c0c000")
    m = chat.schreiben(pid, "timo", "Bitte so", bilder=[foto], vorbilder=[vb], art="wunsch")
    assert len(m["bilder"]) == 2 and m["vorbilder"] == [m["bilder"][1]]
    gelesen = chat.mit_pfaden(pid, chat.lesen(pid)[-1])
    info = gelesen["bilder_info"]
    assert [i["vorbild"] for i in info] == [False, True] and info[1]["etikett"] == chat.VORBILD_ETIKETT
    assert gelesen["vorbilder_pfade"] == [info[1]["pfad"]] and Path(info[1]["pfad"]).is_file()
    assert "Textur" in gelesen["vorbild_hinweis"]
    # nur Vorbild, kein Text: erlaubt; ohne Vorbilder kein Zusatzfeld
    assert chat.schreiben(pid, "timo", "", vorbilder=[vb])["vorbilder"]
    ohne = chat.mit_pfaden(pid, chat.schreiben(pid, "timo", "nur Foto", bilder=[foto]))
    assert "bilder_info" not in ohne and "vorbilder" not in ohne


def test_mcp_liefert_vorbild_von_timo(ws, tmp_path):
    import mcp_server
    from core.dienste import chat, projekte, runden
    pid = projekte.anlegen("P", "godot")["id"]
    vb = _bild(tmp_path / "muster.png")
    runden.lebenszeichen(pid, True)
    w = chat.schreiben(pid, "timo", "Form wie im Bild", bilder=[_bild(tmp_path / "s.png")], vorbilder=[vb],
                       bezug={"bereich": "b", "modell": "m", "version": 1}, art="wunsch")
    r = mcp_server.call_tool("chat_offen", {"projekt": pid})
    d = json.loads(r["content"][0]["text"])
    eintrag = d[pid]["an_ki"][0]
    assert eintrag["id"] == w["id"] and len(eintrag["vorbilder_pfade"]) == 1
    texte = [t["text"] for t in r["content"] if t["type"] == "text"]
    assert any(t.startswith("VORBILD von Timo") and "Textur" in t for t in texte)
    assert sum(1 for t in r["content"] if t["type"] == "image") == 2
    # chat_warten liefert die Kennzeichnung im JSON
    chat.schreiben(pid, "timo", "Noch eins", vorbilder=[vb], art="wunsch")
    erg = json.loads(mcp_server.call_tool("chat_warten", {"projekt": pid, "timeout": 1,
                                                         "seit": {pid: w["nr"]}})["content"][0]["text"])
    assert erg["neu"][0]["bilder_info"][0]["vorbild"] is True
    # Runde lesen: Wunsch mit Vorbild
    rl = mcp_server.call_tool("runde_lesen", {"projekt": pid})
    rd = json.loads(rl["content"][0]["text"])
    ws_ = [x for mo in rd["modelle"] for x in mo["wuensche"]]
    assert any(x.get("vorbilder_pfade") and "Textur" in x.get("vorbild_hinweis", "") for x in ws_)
    assert any(t["type"] == "text" and t["text"].startswith("VORBILD von Timo") for t in rl["content"])


# ---------------------------------------------------------------- Oberfläche: Anhängen
def test_anhang_wege_datei_ziehen_zwischenablage(fenster, ws, tmp_path):
    from app.ui.vorbild_anhang import VorbildAnhang
    a = VorbildAnhang(fenster)                                       # im Fenster wie in der App
    a.bild_dazu([_bild(tmp_path / "eins.png"), tmp_path / "text.txt", _bild(tmp_path / "eins.png")])
    assert len(a.bilder()) == 1 and not a.zeile.isHidden()
    # Ziehen: Datei-URL
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(_bild(tmp_path / "zwei.jpg", "#102030")))])
    assert a.mime_hat_bild(mime) and a.aus_mime(mime)
    # Zwischenablage: Bilddaten (wie „Bild kopieren“ im Browser)
    img = QImage(40, 30, QImage.Format_RGB32)
    img.fill(QColor("#ff8800"))
    QGuiApplication.clipboard().setImage(img)
    assert a.aus_zwischenablage()
    assert len(a.bilder()) == 3 and all(Path(p).is_file() for p in a.bilder())
    # ✕ entfernt
    a.entfernen(a.bilder()[0])
    assert len(a.bilder()) == 2
    a.leeren()
    assert a.bilder() == []


def test_strg_v_und_ziehen_ins_textfeld(fenster, ws, tmp_path):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QDropEvent
    from PySide6.QtTest import QTest
    _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.allgemeiner_wunsch()
    img = QImage(40, 30, QImage.Format_RGB32)
    img.fill(QColor("#00aaff"))
    QGuiApplication.clipboard().setImage(img)
    s.neu_text.setFocus()
    QTest.keyClick(s.neu_text, Qt.Key_V, Qt.ControlModifier)
    assert len(s.neu_vorbild.bilder()) == 1 and s.neu_text.text() == ""
    QGuiApplication.clipboard().setText("nur Text")                  # Text wird wie gewohnt eingefügt
    QTest.keyClick(s.neu_text, Qt.Key_V, Qt.ControlModifier)
    assert s.neu_text.text() == "nur Text" and len(s.neu_vorbild.bilder()) == 1
    # Datei ins Feld „Allgemeiner Wunsch“ ziehen
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(_bild(tmp_path / "gezogen.png")))])
    ev = QDropEvent(QPointF(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    # (synthetische Drop-Ereignisse stellt Qt offscreen nicht zu – deshalb direkt an den Filter am Feld)
    assert s.anm_vorbild._filter.eventFilter(s.anmerkung.viewport(), ev)
    assert len(s.anm_vorbild.bilder()) == 1
    s.wunsch_abbrechen(melden=False)
    assert s.neu_vorbild.bilder() == []


# ---------------------------------------------------------------- Oberfläche: Speichern, Anzeige, Nachbessern
def test_markierung_mit_vorbild_speichern_und_zeigen(fenster, ws, tmp_path):
    from app.ui import entscheidung
    from core.dienste import chat, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.ansicht.bild_speichern = lambda ziel, fertig=None: False
    s._neu_punkt = ([0, 1, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    s.neu_box.show()
    s.neu_vorbild.bild_dazu([_bild(tmp_path / "a.png"), _bild(tmp_path / "b.jpg", "#203040")])
    s.neu_text.setText("Kappe wie im Vorbild")
    s._marke_anlegen()
    mk = versionen.markierungen_lesen(vd)[0]
    assert len(mk["vorbilder"]) == 2 and all((vd / r).is_file() for r in mk["vorbilder"])
    assert s.neu_vorbild.bilder() == []
    warte(sek=0.1)
    from PySide6.QtWidgets import QWidget
    assert s.findChildren(QWidget, "vorbild_zeile"), "Wunschliste zeigt die Vorbilder"
    # allgemeiner Wunsch über das Feld mit Vorbild
    s.anmerkung.setPlainText("Insgesamt wie das Foto")
    s.anm_vorbild.bild_dazu([_bild(tmp_path / "c.png", "#605040")])
    assert s._allgemein_hinzufuegen()
    mk2 = versionen.markierungen_lesen(vd)[1]
    assert mk2.get("allgemein") and len(mk2["vorbilder"]) == 1 and s.anm_vorbild.bilder() == []
    # Nachbessern: Vorbilder gehen als vorbilder mit in den Chat
    entscheidung.wuensche_in_chat(fenster.kontext, "ki")
    ws_ = [x for x in chat.lesen(pid) if x.get("art") == "wunsch"]
    assert len(ws_) == 2
    assert len(ws_[0]["vorbilder"]) == 2 and len(ws_[0]["bilder"]) == 3      # Bildschirmfoto/Vorschau + 2 Vorbilder
    assert len(ws_[1]["vorbilder"]) == 1
    # Chat-Blase zeigt die Vorbilder mit Etikett
    fenster.zeige("chat")
    warte(sek=0.3)
    seite = fenster.seiten["chat"]
    from PySide6.QtWidgets import QLabel
    etiketten = [lab for bl in seite.panel.verlauf.blasen for lab in bl.findChildren(QLabel, "chat_vorbild_etikett")]
    assert len(etiketten) == 3 and all(e.text() == "Vorbild" for e in etiketten)


def test_pruefstand_wunsch_mit_vorbild(fenster, ws, tmp_path):
    from core.dienste import versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    ps = s.pruefstand
    assert ps.neu_vorbild is not None and ps.neu_vorbild.b_bild.text().startswith("📎 Vorbild-Bild")
    s.pruefstand_offen = lambda: True
    s.pruefstand_stand = lambda: ("intakt", None)
    s.ansicht.bild_speichern = lambda ziel, fertig=None: False
    s._neu_allgemein = True
    s._neu_ziel = "pruefstand"
    ps.neu_box.show()
    ps.neu_text.setText("Farbe wie im Muster")
    ps.neu_vorbild.bild_dazu([_bild(tmp_path / "p.png")])
    s._marke_anlegen()
    mk = versionen.markierungen_lesen(vd)[-1]
    assert mk["text"] == "Farbe wie im Muster" and len(mk["vorbilder"]) == 1 and (vd / mk["vorbilder"][0]).is_file()
    assert ps.neu_vorbild.bilder() == []


def test_abbrechen_mit_vorbild_fragt_nach(fenster, ws, tmp_path):
    _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.allgemeiner_wunsch()
    assert not s._wunsch_inhalt()
    s.neu_vorbild.bild_dazu([_bild(tmp_path / "x.png")])
    assert s._wunsch_inhalt()                                        # Klick daneben fragt erst nach
    s.wunsch_abbrechen(melden=False)
    assert s.neu_vorbild.bilder() == [] and not s._wunsch_inhalt()


def test_neue_dateien_ohne_private_namen():
    wurzel = Path(__file__).resolve().parent.parent
    for rel in ("app/ui/vorbild_anhang.py", "tests/test_bw1.py"):
        text = (wurzel / rel).read_text(encoding="utf-8")
        for wort in ("/ho" + "me/", "/me" + "dia/", "@gm" + "ail", "hyd" + "rant"):
            assert wort not in text.lower(), (rel, wort)
