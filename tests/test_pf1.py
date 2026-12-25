"""PF1: Klickgeschwindigkeit – Bildspeicher für Vorschaubilder, aufgeschobener Neuaufbau versteckter Seiten,
Fortschritt ohne Neuaufbau, Modul-Zwischenspeicher in kern, Lese-Zwischenspeicher des Chats. Offscreen, neutrale Demodaten."""

from __future__ import annotations

import os

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QStackedWidget, QWidget

from tests.test_gui import _auswahl, _auftrag_anlegen, fenster, warte, ws  # noqa: F401


def _bild(pfad, b=640, h=480, farbe="#3070c0"):
    img = QImage(b, h, QImage.Format_RGB32)
    img.fill(QColor(farbe))
    img.save(str(pfad))
    return pfad


# ---------------------------------------------------------------- Bildspeicher
def test_vorschau_klein_und_gemerkt(tmp_path):
    from app.ui import faul
    faul.leeren()
    p = _bild(tmp_path / "a.png")
    pm = faul.vorschau(p, 100)
    assert (pm.width(), pm.height()) == (100, 75)                  # längste Seite = kante, Seitenverhältnis bleibt
    assert faul.vorschau(p, 100) is pm                             # zweites Mal aus dem Speicher
    assert faul.vorschau(p, 50).width() == 50                      # andere Größe = eigener Eintrag
    klein = _bild(tmp_path / "klein.png", 40, 30)
    assert faul.vorschau(klein, 100).width() == 40                 # kleine Bilder werden nicht vergrößert
    assert faul.vorschau(tmp_path / "fehlt.png", 100).isNull()


def test_vorschau_liest_geaenderte_datei_neu(tmp_path):
    from app.ui import faul
    faul.leeren()
    p = _bild(tmp_path / "a.png", farbe="#ff0000")
    alt = faul.vorschau(p, 64)
    assert alt.toImage().pixelColor(5, 5).red() > 200
    _bild(p, 320, 320, farbe="#00ff00")                            # neu geschrieben (andere Größe/Zeit)
    st = os.stat(p)
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    neu = faul.vorschau(p, 64)
    assert neu is not alt and neu.toImage().pixelColor(5, 5).green() > 200 and neu.width() == 64


# ---------------------------------------------------------------- Aufschieben versteckter Seiten
class _Seite(QWidget):
    def __init__(self):
        super().__init__()
        self.gebaut = 0

    def neu(self):
        from app.ui import faul
        if faul.aufschieben(self, self.neu):
            return
        self.gebaut += 1

    def showEvent(self, e):
        super().showEvent(e)
        from app.ui import faul
        faul.nachholen(self, self.neu)


def test_versteckte_seite_baut_beim_zeigen_oder_in_ruhe(monkeypatch):
    from app.ui import faul
    monkeypatch.setattr(faul, "LEERLAUF_MS", 150)
    stapel = QStackedWidget()
    a, b = _Seite(), _Seite()
    stapel.addWidget(a)
    stapel.addWidget(b)
    stapel.show()
    warte(sek=0.1)
    a.neu()
    assert a.gebaut == 1                                           # sichtbar: sofort
    for _ in range(5):                                             # versteckt: viele Änderungen …
        b.neu()
    assert b.gebaut == 0
    stapel.setCurrentWidget(b)                                     # … beim Zeigen genau ein Aufbau
    assert b.gebaut == 1
    stapel.setCurrentWidget(a)
    warte(sek=0.1)
    b.neu()
    b.neu()
    assert b.gebaut == 1
    assert warte(lambda: b.gebaut == 2, 2)                         # nach kurzer Ruhe von selbst vorgebaut (einmal)
    warte(sek=0.3)
    assert b.gebaut == 2
    stapel.setCurrentWidget(b)                                     # schon frisch: kein weiterer Aufbau
    assert b.gebaut == 2
    stapel.close()


def test_einzeln_gebaute_seite_baut_immer_sofort():
    s = _Seite()                                                   # nicht im Stapel (z. B. in Tests einzeln)
    s.neu()
    assert s.gebaut == 1


def test_bibliothek_baut_erst_beim_zeigen(fenster, ws):
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("auftraege")
    bib = fenster.seiten["bibliothek"]
    aufrufe = []
    alt = bib.neu
    bib.neu = lambda *a: (aufrufe.append(1), alt(*a))
    fenster.kontext.aktualisieren()
    assert bib._faul_veraltet                                      # versteckt: nur vorgemerkt
    fenster.zeige("bibliothek")
    warte(sek=0.2)
    assert not bib._faul_veraltet
    kacheln = [bib.raster.itemAt(i).widget() for i in range(bib.raster.count())]
    assert any(getattr(k, "name", "") for k in kacheln)            # Kachel des Modells ist da
    k = next(k for k in kacheln if getattr(k, "bilder", None))
    assert k._bild(0) is not None and not k._bild(0).isNull()      # Vorschaubild wird klein gelesen


# ---------------------------------------------------------------- Aufträge: Fortschritt ohne Neuaufbau
def test_auftraege_fortschritt_ohne_neuaufbau(fenster, ws):
    from core.dienste import auftraege
    pid, b, m, n, vd = _auswahl(fenster, ws)
    aid = _auftrag_anlegen(pid, b, m)
    auftraege.status_setzen(pid, aid, "in_arbeit")
    fenster.zeige("auftraege")
    av = fenster.seiten["auftraege"]
    job = {"id": "j1", "art": "kneten", "status": "laeuft", "meldung": "Knete", "anteil": 0.1,
           "daten": {"projekt": pid, "bereich": b, "modell": m, "auftrag": aid}}
    fenster.kontext.jobs["j1"] = job
    fenster.kontext.job_ereignis.emit({"typ": "job", "job": dict(job)})     # neuer Job: Tafel einmal neu
    karte = av._karten[aid]
    assert karte._fortschritt[1].value() == 100
    aufrufe = []
    alt = av.neu
    av.neu = lambda *a: (aufrufe.append(1), alt(*a))
    for anteil in (0.3, 0.6):                                      # nur Fortschritt: kein Neuaufbau
        job.update(anteil=anteil, meldung="Knete weiter")
        fenster.kontext.job_ereignis.emit({"typ": "job", "job": dict(job)})
    assert not aufrufe and av._karten[aid] is karte
    assert karte._fortschritt[1].value() == 600 and "60 %" in karte._fortschritt[0].text()
    job.update(status="fertig", anteil=1.0)                        # Statuswechsel: jetzt neu
    fenster.kontext.job_ereignis.emit({"typ": "job", "job": dict(job)})
    assert aufrufe


# ---------------------------------------------------------------- kern: Modul-Zwischenspeicher
def test_kern_modul_gemerkt_und_ersetzbar(monkeypatch):
    import sys
    import types
    from app import kern
    assert kern.rufe("pfade.werkstatt")[0] and kern.modul("pfade") is sys.modules["core.pfade"]
    assert kern.modul("pfade") is kern.modul("pfade")
    ersatz = types.ModuleType("core.pfade")
    ersatz.werkstatt = lambda: "ersatz"
    monkeypatch.setitem(sys.modules, "core.pfade", ersatz)            # sys.modules bleibt maßgeblich
    assert kern.wert("pfade.werkstatt") == "ersatz"
    assert kern.rufe("gibtsnicht.x")[0] is False


# ---------------------------------------------------------------- Chat: neue Nachricht sichtbar (Lese-Zwischenspeicher)
def test_chat_cache_neue_nachricht_sichtbar(ws):
    from core.dienste import chat, projekte
    p = projekte.anlegen("Testprojekt", "godot")["id"]
    chat.schreiben(p, "ki", "eins")
    assert [m["text"] for m in chat.lesen(p)] == ["eins"]
    chat.schreiben(p, "timo", "zwei")
    assert [m["text"] for m in chat.lesen(p)] == ["eins", "zwei"]           # angehängt: sofort da
    datei = chat.pfad(p)
    roh = datei.read_bytes()
    tmp = datei.with_suffix(".neu")
    tmp.write_bytes(roh.splitlines(keepends=True)[0])                       # Datei ersetzt (neuer inode, kürzer)
    os.replace(tmp, datei)
    assert [m["text"] for m in chat.lesen(p)] == ["eins"]
    chat.lesen(p)[0]["text"] = "verändert"                                  # Kopien: der Speicher bleibt heil
    assert chat.lesen(p)[0]["text"] == "eins"


def test_chat_seite_zeigt_neue_nachricht_nach_wechsel(fenster, ws):
    from core.dienste import chat
    pid, b, m, n, vd = _auswahl(fenster, ws)
    chat.schreiben(pid, "ki", "Alt eins")
    chat.schreiben(pid, "ki", "Alt zwei")
    fenster.chat_pruefen()
    fenster.zeige("chat")
    warte(sek=0.2)
    fenster.seiten["chat"].panel.neu_laden(erzwingen=True)                  # jetzt gelesen: „● neu“-Marken einmal weg
    vorher = list(fenster.seiten["chat"].panel.verlauf.blasen)
    assert [bl.m["text"] for bl in vorher][-2:] == ["Alt eins", "Alt zwei"]
    fenster.zeige("auftraege")
    chat.schreiben(pid, "ki", "Neu während Aufträge")
    fenster.chat_pruefen()
    fenster.zeige("chat")
    warte(sek=0.2)
    texte = [bl.m["text"] for bl in fenster.seiten["chat"].panel.verlauf.blasen]
    assert texte and texte[-1] == "Neu während Aufträge"
    nachher = fenster.seiten["chat"].panel.verlauf.blasen
    assert nachher[:len(vorher)] == vorher                                  # alte Blasen bleiben stehen (nur eine neue gebaut)
    fenster.seiten["chat"].panel.verlauf.zeige([], pid, {"bis_nr": 0, "ids": []}, set(), "leer", lambda b: None)
    assert fenster.seiten["chat"].panel.verlauf.blasen == []                # leer: ganz neu
