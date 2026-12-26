"""AU4: Ton am 3D-Clip in der 3D-Welt (Zuordnen, synchrones Mitspielen mit Schleifen, Stummschalten, Weg zur Ton-Welt)
und der Layout-Rest aus LA1 (Warte- und Rundenleiste in einer Zeile, Bühne bei 1536×832 ≥ ~300 px).

Alle Töne sind synthetisch (numpy-Sinus). Offscreen entstehen keine Spieler (stumm); der echte Wiedergabeweg wird mit
einer Spieler-Attrappe geprüft."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Signal

from tests.test_au2 import _sinus
from tests.test_au3 import glb_mit_clip
from tests.test_gui import fenster, warte, ws  # noqa: F401

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")

PROG = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------------------------- Hilfen
def _modell_mit_ton(tmp_path, schleife=False):
    """Projekt mit einem Modell (Clip „Oeffnen“, 2 s, Knoten Wurzel/Tuer) und zwei Tönen (einer mit 2 Varianten)."""
    from core.dienste import geraeusche, projekte, ton
    p = projekte.anlegen("Tonprobe", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Tore")
    m = projekte.modell_anlegen(p, b, "Werkstor")
    n, vd = projekte.neue_version(p, b, m)
    glb_mit_clip(vd / "modell.glb")
    (vd / "manifest.json").write_text(json.dumps({"modell": m, "version": n, "status": "abnahme"}))
    knall = ton.anlegen(p, "Tür knallt", "sfx", datei=_sinus(tmp_path / "knall.wav", 0.4, 300))
    ton.neue_version(p, knall["id"], _sinus(tmp_path / "knall2.wav", 0.4, 320), quelle_art="hand")
    td = ton.ton_pfad(p, knall["id"])
    ton.manifest_aendern(td / "versionen" / "v2", variante=2)            # zwei Varianten
    felder = {"schleife": {"start_s": 0.2, "ende_s": 0.8, "sample_rate_hz": 48000, "loop_start_sample": 9600,
                           "loop_end_sample": 38400}} if schleife else {}
    motor = ton.anlegen(p, "Motor", "sfx", datei=_sinus(tmp_path / "motor.wav", 1.0, 110), **felder)
    assert len(geraeusche.varianten(p, knall["id"])) == 2
    return p, b, m, n, vd, knall["id"], motor["id"]


class _FakeAnsicht(QObject):
    clip_stand = Signal(dict)


class _FakeSpieler(QObject):
    """Wie app.ui.ton.spieler.Spieler, merkt sich nur die Aufrufe."""
    alle: list = []

    def __init__(self, parent=None):
        super().__init__(parent)
        self.schleife, self.bereich, self.pfad, self.an = False, None, None, False
        self.aufrufe: list = []
        _FakeSpieler.alle.append(self)

    verfuegbar = True

    def laden(self, pfad, behalten=False):
        self.pfad = pfad
        self.aufrufe.append(("laden", pfad))

    def abspielen(self):
        self.an = True
        self.aufrufe.append(("abspielen", self.bereich))

    def stop(self):
        self.an = False
        self.aufrufe.append(("stop",))

    def laeuft(self):
        return self.an


def _stand(ansicht, name, zeit, laeuft=True, dauer=2.0, schleife=False, **mehr):
    ansicht.clip_stand.emit({"name": name, "zeit": zeit, "dauer": dauer, "laeuft": laeuft, "tempo": 1.0,
                             "schleife": schleife, **mehr})


# ---------------------------------------------------------------------------------------------- Kern
def test_kern_wiedergabe_auswahl_ids(ws, tmp_path):
    from core.dienste import ton, ton_clip
    p, b, m, n, vd, knall, motor = _modell_mit_ton(tmp_path, schleife=True)
    # Knotenpfade aus dem GLB
    info = ton_clip.modell_info(vd)
    assert info["pfade"] == ["Wurzel", "Wurzel/Tuer"] and info["clips"] == {"Oeffnen": 2.0}
    # Auswahl: Bezug auf dieses Modell zuerst, Stimmen nie
    ton.speichern(p, motor, bezug={"modell": m, "bereich": b, "clip": "Oeffnen"})
    ton.anlegen(p, "Durchsage", "stimme", datei=_sinus(tmp_path / "s.wav", 0.3, 200))
    aus = ton_clip.ton_auswahl(p, m, "Oeffnen")
    assert [t["id"] for t in aus] == [motor, knall] and aus[0]["passt"] == 2 and aus[0]["schleife"]
    assert aus[1]["varianten"] == 2
    # stabile, freie IDs
    i1 = ton_clip.neue_id(p, b, m, knall, "Oeffnen", "einmal")
    ton_clip.ton_an_clip(p, b, m, ton=knall, clip="Oeffnen", zeit_s=0.5, id=i1)
    i2 = ton_clip.neue_id(p, b, m, knall, "Oeffnen", "einmal")
    assert i1 != i2 and i2.endswith("_2")
    ton_clip.ton_an_clip(p, b, m, ton=knall, clip="Oeffnen", zeit_s=1.5, id=i2, knoten="Wurzel/Tuer")
    ton_clip.ton_an_clip(p, b, m, ton=motor, clip="Oeffnen", zeit_s=0.2, art="start", id="m_an")
    ton_clip.ton_an_clip(p, b, m, ton=motor, clip="Oeffnen", zeit_s=1.8, art="stop", id="m_aus")
    w = ton_clip.wiedergabe(p, b, m, n)
    liste = w["clips"]["Oeffnen"]
    assert [e["id"] for e in liste] == ["m_an", i1, i2, "m_aus"]                 # nach Zeit sortiert
    e = next(x for x in liste if x["id"] == i1)
    assert e["name"] == "Tür knallt" and len(e["lokal"]) == 2 and all(Path(x).name == "ton.wav" for x in e["lokal"])
    an = liste[0]
    assert an["bereich_s"] == pytest.approx((0.2, 0.8)) and an["loop_id"] == liste[-1]["loop_id"]
    assert not w["fehlt"]
    assert "bei 1,5 s" in ton_clip.ereignis_text(liste[2], "Tür knallt") and "Tuer" in ton_clip.ereignis_text(liste[2])
    assert ton_clip.ereignis_text(an, "Motor").endswith("Schleife an")
    # verworfene Version zählt nicht
    ton.manifest_aendern(ton.ton_pfad(p, knall) / "versionen" / "v2", status="verworfen")
    assert len(ton_clip.lokale_dateien(p, knall)) == 1
    # ohne Version/Modell: leer, kein Fehler
    assert ton_clip.wiedergabe(p, b, "gibt_es_nicht", None) == {"clips": {}, "zustaende": {}, "fehlt": []}


# ---------------------------------------------------------------------------------------------- Wiedergabe
def _engine(ws, tmp_path, ausgabe=False):
    from app.ui.clip_ton import ClipTon
    from core.dienste import ton_clip
    p, b, m, n, vd, knall, motor = _modell_mit_ton(tmp_path, schleife=True)
    ton_clip.ton_an_clip(p, b, m, ton=knall, clip="Oeffnen", zeit_s=0.0, id="knall_anfang")
    ton_clip.ton_an_clip(p, b, m, ton=knall, clip="Oeffnen", zeit_s=0.5, id="knall_mitte")
    ton_clip.ton_an_clip(p, b, m, ton=motor, clip="Oeffnen", zeit_s=0.6, art="start", id="m_an")
    ton_clip.ton_an_clip(p, b, m, ton=motor, clip="Oeffnen", zeit_s=1.6, art="stop", id="m_aus")
    a = _FakeAnsicht()
    ct = ClipTon(a, ausgabe=ausgabe)
    ct.laden(p, b, m, n)
    return a, ct


def _ids(ct, ab=0):
    return [x["id"] for x in ct.protokoll[ab:]]


def test_wiedergabe_synchron_schleife_pause(ws, tmp_path):
    from app.ui.clip_ton import ausgabe_moeglich
    assert not ausgabe_moeglich()                       # offscreen: stumm, ohne Spieler
    a, ct = _engine(ws, tmp_path)
    assert ct.anzahl() == {"Oeffnen": 4} and not ct.ausgabe
    _stand(a, "Oeffnen", 0.0)
    assert _ids(ct) == ["knall_anfang"]
    _stand(a, "Oeffnen", 0.55)
    assert _ids(ct) == ["knall_anfang", "knall_mitte"]
    _stand(a, "Oeffnen", 0.7)
    assert _ids(ct)[-1] == "m_an" and ct.laeuft() == [ct.ereignisse("Oeffnen")[2]["loop_id"]]
    # der feine Takt rechnet zwischen den Meldungen weiter (hier: ohne neue Meldung bis über 1,6 s)
    assert warte(lambda: "m_aus" in _ids(ct), sek=3.0)
    assert ct.laeuft() == []
    # Pause beendet alles, Weiterspielen nach der Stelle holt nichts nach
    _stand(a, "Oeffnen", 1.7, laeuft=False)
    n0 = len(ct.protokoll)
    _stand(a, "Oeffnen", 1.7)
    _stand(a, "Oeffnen", 1.9)
    assert _ids(ct, n0) == []
    # einmal bis zum Ende
    _stand(a, "Oeffnen", 2.0, laeuft=False, ende=True)
    assert ct._clip is None


def test_wiedergabe_clip_in_schleife(ws, tmp_path):
    a, ct = _engine(ws, tmp_path)
    _stand(a, "Oeffnen", 0.0, schleife=True)
    _stand(a, "Oeffnen", 1.0, schleife=True)
    n0 = len(ct.protokoll)
    _stand(a, "Oeffnen", 0.1, schleife=True)            # Viewer ist wieder am Anfang: neuer Durchlauf
    neu = _ids(ct, n0)
    assert neu[:2] == ["m_aus", "knall_anfang"], neu        # Rest des alten Durchlaufs, dann der neue
    _stand(a, "Oeffnen", 0.7, schleife=True)
    assert _ids(ct, n0).count("knall_mitte") == 1 and _ids(ct, n0).count("m_an") == 1
    # Regler ziehen (Pose) stoppt die Schleife
    assert ct.laeuft()
    _stand(a, "Oeffnen", 0.9, laeuft=False, schleife=True)
    assert ct.laeuft() == []
    # Stopp (kein Clip) und anderer Clip
    _stand(a, "Oeffnen", 0.0)
    _stand(a, "", 0.0, laeuft=False)
    assert ct._clip is None


def test_wiedergabe_mit_spieler_attrappe(ws, tmp_path, monkeypatch):
    """Der echte Weg (QtMultimedia) mit einer Attrappe: einmal = stop+abspielen, Schleife mit Bereich, 🔇 stoppt."""
    import app.ui.ton.spieler as sp_mod
    monkeypatch.setattr(sp_mod, "Spieler", _FakeSpieler)
    _FakeSpieler.alle = []
    a, ct = _engine(ws, tmp_path, ausgabe=True)
    monkeypatch.setattr("app.merker.setze", lambda *_a, **_k: None)
    _stand(a, "Oeffnen", 0.0)
    _stand(a, "Oeffnen", 0.7)
    einmal = [s for s in _FakeSpieler.alle if not s.schleife]
    schleife = [s for s in _FakeSpieler.alle if s.schleife]
    assert len(einmal) == 2 and all(("abspielen", None) in s.aufrufe for s in einmal)
    assert len(schleife) == 1 and schleife[0].an and schleife[0].bereich == pytest.approx((0.2, 0.8))
    assert schleife[0].aufrufe[1] == ("abspielen", None)          # Anlauf von vorn, danach nur der Bereich
    # Pause: alles aus
    _stand(a, "Oeffnen", 0.8, laeuft=False)
    assert not schleife[0].an and not any(s.an for s in einmal)
    # stumm: nichts klingt, Protokoll sagt stumm
    ct.stumm_setzen(True)
    n = len(_FakeSpieler.alle)
    _stand(a, "Oeffnen", 0.0)
    _stand(a, "Oeffnen", 0.7)
    assert len(_FakeSpieler.alle) == n and ct.protokoll[-1]["stumm"] and ct.laeuft() == []
    ct.stumm_setzen(False)
    # Probehören ohne Clip
    ct.probe(ct.ereignisse("Oeffnen")[0])
    assert ct.protokoll[-1]["aktion"] == "probe"


# ---------------------------------------------------------------------------------------------- 3D-Ansicht
def _seite(fenster, tmp_path, zuordnen=True):
    from core.dienste import ton_clip
    p, b, m, n, vd, knall, motor = _modell_mit_ton(tmp_path)
    if zuordnen:
        ton_clip.ton_an_clip(p, b, m, ton=knall, clip="Oeffnen", zeit_s=0.5, id="knall")
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.neu()
    warte(sek=0.3)
    return s, (p, b, m, n, vd, knall, motor)


def test_ansicht_knopf_marken_menue(fenster, tmp_path):  # noqa: F811
    s, (p, b, m, n, vd, knall, motor) = _seite(fenster, tmp_path)
    cl = s.clipleiste
    assert cl.isVisible() and cl.eintrag()["name"] == "Oeffnen"
    tk = s.ton_knoepfe
    assert tk.b_ton.isVisible() and tk.b_ton.text() == "🔊 1"
    assert tk.b_stumm.isVisible()
    assert "🔊" in cl.wahl.itemText(0) and cl.ton_anzahl() == {"Oeffnen": 1}
    assert cl.regler.marken == pytest.approx([0.25])
    # Hovercard erklärt den Ton
    assert "Tür knallt" in tk.b_ton.property("hk_text") and "0,5 s" in tk.b_ton.property("hk_text")
    # 🔊 steht direkt hinter der Clip-Auswahl
    lay = cl._sl
    assert lay.indexOf(tk.b_ton) == lay.indexOf(cl.wahl) + 1
    # Menü: Eintrag mit Probehören / Ändern / In „Ton kneten“ öffnen / Entfernen, dazu „Ton zuordnen …“
    menue = tk.menue_bauen()
    texte = [a.text() for a in menue.actions()]
    assert any("Tür knallt" in t for t in texte) and any("Ton zuordnen" in t for t in texte)
    unter = next(a.menu() for a in menue.actions() if a.menu() is not None)
    assert [a.text().split("  ")[-1] for a in unter.actions()] == ["Probehören", "Ändern …", "In „Ton kneten“ öffnen",
                                                                   "Entfernen"]
    # Abspielen im Viewer (Clip-Stand) löst den Ton aus – offscreen stumm
    s.ansicht.clip_stand.emit({"name": "Oeffnen", "zeit": 0.0, "dauer": 2.0, "laeuft": True, "tempo": 1.0})
    s.ansicht.clip_stand.emit({"name": "Oeffnen", "zeit": 0.6, "dauer": 2.0, "laeuft": True, "tempo": 1.0})
    assert [x["id"] for x in s.clip_ton.protokoll] == ["knall"]
    s.ansicht.clip_stand.emit({"name": "Oeffnen", "zeit": 0.6, "dauer": 2.0, "laeuft": False, "tempo": 1.0})
    # Stumm-Knopf
    tk.b_stumm.click()
    assert s.clip_ton.stumm and tk.b_stumm.text() == "🔇 Ton aus"
    tk.b_stumm.click()
    assert not s.clip_ton.stumm and tk.b_stumm.text() == "🔈 Ton an"
    # Weg zur Ton-Welt
    e = s.clip_ton.ereignisse("Oeffnen")[0]
    assert tk.zum_ton(e)
    warte(sek=0.2)
    det = fenster.seiten["ton_detail"]
    assert fenster.welt == "ton" and det.tid == knall
    # … und zurück: „🧊 Zum Modell“ im Ton-Detail (über bezug)
    assert det.b_zum_modell.isVisibleTo(det)
    det.b_zum_modell.click()
    warte(sek=0.3)
    assert fenster.welt == "3d" and fenster.kontext.modell == m and cl.eintrag()["name"] == "Oeffnen"
    # Entfernen
    tk.entfernen(e)
    assert tk.b_ton.text() == "🔊+" and not tk.b_stumm.isVisible() and cl.regler.marken == []
    assert json.loads((vd / "beilagen" / "ton.json").read_text())["ereignisse"] == []


def test_dialog_zuordnen_und_aendern(fenster, tmp_path):  # noqa: F811
    s, (p, b, m, n, vd, knall, motor) = _seite(fenster, tmp_path, zuordnen=False)
    tk = s.ton_knoepfe
    assert tk.b_ton.text() == "🔊+" and not tk.b_stumm.isVisible()
    s.clipleiste._clip_stand({"name": "Oeffnen", "zeit": 0.8, "dauer": 2.0, "laeuft": False})
    d = tk.dialog()
    assert d.windowTitle() == "Ton zuordnen" and d.ton.count() == 2 and d.zeit.value() == pytest.approx(0.8)
    assert d.zeit.maximum() == pytest.approx(2.0) and d.clip.currentData() == "Oeffnen"
    assert [d.knoten.itemData(i) for i in range(d.knoten.count())] == ["", "Wurzel", "Wurzel/Tuer"]
    assert d.ampel_stufe == "gruen"
    # unbekannter Knoten → gelbe Ampel
    d.knoten.setEditText("Gibtsnicht")
    d.pruefen_live()
    assert d.ampel_stufe == "gelb" and "Gibtsnicht" in d.ampel.text()
    d.knoten.setCurrentIndex(2)
    d.ton.setCurrentIndex(d.ton.findData(motor))
    d.art.setze(1)
    d.pruefen_live()
    assert "Schleife" in d.art_text.text()
    d._pruefen()
    assert d.result() and d.ergebnis["geschrieben"]
    tk.nach_dialog(d)
    beil = json.loads((vd / "beilagen" / "ton.json").read_text())["ereignisse"]
    assert len(beil) == 1 and beil[0]["art"] == "start" and beil[0]["knoten"] == "Wurzel/Tuer" and beil[0]["loop_id"]
    assert beil[0]["zeit_s"] == pytest.approx(0.8) and beil[0]["ton"] == f"ton:{motor}"
    assert tk.b_ton.text() == "🔊 1"
    from core.dienste import ton
    assert ton.lade(p, motor)["bezug"] == {"modell": m, "bereich": b, "clip": "Oeffnen"}
    # Ändern: gleiche Art → gleiche ID, neue Zeit
    e = s.clip_ton.ereignisse("Oeffnen")[0]
    d2 = tk.dialog(e)
    assert d2.windowTitle() == "Ton ändern" and d2.ton.currentData() == motor and d2.art.index() == 1
    d2.zeit.setValue(1.2)
    d2._pruefen()
    tk.nach_dialog(d2)
    beil = json.loads((vd / "beilagen" / "ton.json").read_text())["ereignisse"]
    assert [(x["id"], x["zeit_s"]) for x in beil] == [(e["id"], 1.2)]
    # Art geändert → neue ID, alte weg
    d3 = tk.dialog(s.clip_ton.ereignisse("Oeffnen")[0])
    d3.art.setze(0)
    d3._pruefen()
    beil = json.loads((vd / "beilagen" / "ton.json").read_text())["ereignisse"]
    assert len(beil) == 1 and beil[0]["art"] == "einmal" and beil[0]["id"] != e["id"]


def test_dialog_ohne_toene(fenster, tmp_path):  # noqa: F811
    from core.dienste import projekte
    p = projekte.anlegen("Leer", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Tore")
    m = projekte.modell_anlegen(p, b, "Tor")
    n, vd = projekte.neue_version(p, b, m)
    glb_mit_clip(vd / "modell.glb")
    (vd / "manifest.json").write_text(json.dumps({"modell": m, "version": n, "status": "abnahme"}))
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.neu()
    warte(sek=0.2)
    d = s.ton_knoepfe.dialog()
    assert not d.leer.isHidden() and d.ton.isHidden() and d.ampel_stufe == "rot"
    d._pruefen()
    assert not d.result() and not (vd / "beilagen" / "ton.json").exists()


def test_seitenwechsel_stoppt(fenster, tmp_path):  # noqa: F811
    s, _ = _seite(fenster, tmp_path)
    s.clip_ton._schleifen["x"] = (None, "t")
    fenster.zeige("auftraege")
    warte(sek=0.2)
    assert s.clip_ton.laeuft() == []


# ---------------------------------------------------------------------------------------------- Layout (LA1-Rest)
def test_leisten_in_einer_zeile_buehne_hoch_genug(fenster):  # noqa: F811
    from tests.test_la1 import _figur_mit_wuenschen, _nichts_abgeschnitten, _ueberlappungen
    s, _vd = _figur_mit_wuenschen(fenster, None)
    fenster.resize(1536, 832)                             # 1080p mit 125 %
    warte(sek=0.6)
    w, r = s.warteleiste, s.rundenleiste
    assert w.isVisible() and r.isVisible() and s.leisten_kompakt() and r.ist_kompakt()
    assert w.mapTo(s, w.rect().topLeft()).y() == r.mapTo(s, r.rect().topLeft()).y()     # eine Zeile
    assert "Runde fertig" in r.b_fertig.text() and len(r.text.text()) < 60
    assert "Bewertungsrunde" in r.text.toolTip()                      # voller Text im Tooltip
    assert s.ansicht.height() >= 295, s.ansicht.height()
    assert not _ueberlappungen(fenster, s), _ueberlappungen(fenster, s)
    _nichts_abgeschnitten(s)
    assert s.werkzeugleiste.height() < 60                             # eine Zeile (kurze Beschriftungen)
    # breit und hoch: alles lang, Vergleichszeile wieder da
    fenster.resize(2048, 1090)
    warte(sek=0.6)
    assert not s._hoehe_knapp and s.vergleich.isVisible() and s.b_ego.text() == "👣 Begehen (Ego)"
    assert not _ueberlappungen(fenster, s)
    # nur die Rundenleiste: volle Breite, langer Text
    s.warteleiste.hide()
    warte(sek=0.3)
    assert not s.leisten_kompakt() and not r.ist_kompakt() and r.b_fertig.text() == "Runde fertig – an die KI"
    assert r.width() > 0.9 * s.leisten_reihe.width()
    # bei 1184 px weiter ohne Überlappung
    s._warteleiste()
    fenster.resize(1184, 860)
    warte(sek=0.6)
    assert s.leisten_kompakt() and not _ueberlappungen(fenster, s)
    _nichts_abgeschnitten(s)


# ---------------------------------------------------------------------------------------------- Repo
def test_repo_sauber():
    """Neue/geänderte Dateien: keine absoluten Nutzerpfade, keine E-Mails, keine Tondateien im Programmordner."""
    dateien = [PROG / "app/ui/clip_ton.py", PROG / "core/dienste/ton_clip.py", PROG / "tests/test_au4.py",
               PROG / "app/ui/clipleiste.py", PROG / "app/ui/runden_leiste.py"]
    pfad = re.compile(r"/(home|media|Users)/[A-Za-z0-9_.-]+/")
    mail = re.compile(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}")
    for f in dateien:
        t = f.read_text(encoding="utf-8")
        assert not pfad.search(t), f
        assert not mail.search(t), f
    endungen = {".wav", ".ogg", ".mp3", ".flac", ".opus", ".m4a"}
    assert not [p for p in PROG.rglob("*") if p.suffix.lower() in endungen and ".git" not in p.parts
                and "__pycache__" not in p.parts]
