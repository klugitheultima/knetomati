"""AU5: Zustands-Töne (Ereignisse mit ``zustand`` spielen beim Umschalten), Prüfpunkt „Ton-Beilage“ in der Prüfliste,
Hinweis „abgenommen – erst mit der nächsten Bereitstellung“ schon im Dialog „Ton zuordnen“ und die Absicherung, dass
``transcribe`` (faster-whisper) nur Audiodaten bekommt, nie einen Dateipfad.

Alle Töne sind synthetisch (numpy-Sinus). Offscreen entstehen keine Spieler (stumm); der echte Wiedergabeweg wird mit
einer Spieler-Attrappe geprüft."""
from __future__ import annotations

import ast
import json
import re
import shutil
import struct
from pathlib import Path

import pytest

from tests.test_au2 import _sinus
from tests.test_au4 import _FakeAnsicht, _FakeSpieler, _stand
from tests.test_gui import fenster, warte, ws  # noqa: F401

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")

PROG = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------------------------- Hilfen
def glb_mit_zustaenden(pfad: Path, clip="Oeffnen", dauer=2.0):
    """Kleines GLB mit Clip und Zuständen aus extras: „Zu“ (Ruhe) und „Offen“ (Ende des Clips)."""
    zeiten = struct.pack("<2f", 0.0, dauer)
    rot = struct.pack("<8f", 0, 0, 0, 1, 0, 0.7071, 0, 0.7071)
    bin_ = zeiten + rot
    j = {"asset": {"version": "2.0", "extras": {"zustaende": [{"name": "Zu"},
                                                              {"name": "Offen", "clip": clip, "stelle": "ende"}]}},
         "scene": 0, "scenes": [{"nodes": [0]}],
         "nodes": [{"name": "Wurzel", "children": [1]}, {"name": "Tuer"}],
         "buffers": [{"byteLength": len(bin_)}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 8}, {"buffer": 0, "byteOffset": 8, "byteLength": 32}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": 2, "type": "SCALAR", "min": [0.0], "max": [dauer]},
                       {"bufferView": 1, "componentType": 5126, "count": 2, "type": "VEC4"}],
         "animations": [{"name": clip, "samplers": [{"input": 0, "output": 1}],
                         "channels": [{"sampler": 0, "target": {"node": 1, "path": "rotation"}}]}]}
    js = json.dumps(j).encode()
    js += b" " * (-len(js) % 4)
    inhalt = struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(bin_), 0x004E4942) + bin_
    pfad.write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + len(inhalt)) + inhalt)


def _modell(tmp_path, status="abnahme"):
    """Projekt mit Tor (Clip „Oeffnen“, Zustände Zu/Offen) und zwei Tönen: Knall (einmal) und Motor (Schleife)."""
    from core.dienste import projekte, ton
    p = projekte.anlegen("Zustandsprobe", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Tore")
    m = projekte.modell_anlegen(p, b, "Rolltor")
    n, vd = projekte.neue_version(p, b, m)
    glb_mit_zustaenden(vd / "modell.glb")
    (vd / "manifest.json").write_text(json.dumps({"modell": m, "version": n, "status": status}))
    knall = ton.anlegen(p, "Tür knallt", "sfx", datei=_sinus(tmp_path / "knall.wav", 0.4, 300))["id"]
    motor = ton.anlegen(p, "Motor", "sfx", datei=_sinus(tmp_path / "motor.wav", 1.0, 110))["id"]
    return p, b, m, n, vd, knall, motor


def _zustands_toene(p, b, m, knall, motor):
    from core.dienste import ton_clip
    ton_clip.ton_an_clip(p, b, m, ton=knall, zustand="Offen", id="auf_knall")
    ton_clip.ton_an_clip(p, b, m, ton=motor, zustand="Offen", art="start", id="motor_an", loop_id="motor")
    ton_clip.ton_an_clip(p, b, m, ton=knall, zustand="Zu", id="zu_knall")


def _abnehmen(p, tid):
    from core.dienste import ton
    td = ton.ton_pfad(p, tid)
    for n in ton.versionen_liste(td):
        ton.manifest_aendern(td / "versionen" / f"v{n}", status="abgenommen")


def _punkt(p, vd):
    from core.dienste import versionen
    return [x for x in versionen.pruefliste(p, None, vd) if x["punkt"] == "Ton-Beilage"]


# ---------------------------------------------------------------------------------------------- Kern
def test_kern_zustand_namen_und_pruefung(ws, tmp_path):
    from core.dienste import ton_clip
    p, b, m, n, vd, knall, motor = _modell(tmp_path)
    namen = ton_clip.zustand_namen(vd / "modell.glb")
    assert {"ruhe", "intakt", "zu", "offen"} <= set(namen)
    assert ton_clip.zustand_kandidaten({"id": "ruhe", "name": "Zu", "art": "ruhe"}) == {"ruhe", "zu", "intakt"}
    assert ton_clip.zustand_schluessel("Tür offen") == ton_clip.zustand_schluessel("tuer_Offen")
    _zustands_toene(p, b, m, knall, motor)
    r = ton_clip.ton_an_clip(p, b, m, ton=knall, zustand="Kaputt", nur_pruefen=True)
    assert any("Zustand „Kaputt“ gibt es im Modell nicht" in w and "Offen" in w for w in r["warnungen"])
    w = ton_clip.wiedergabe(p, b, m, n)
    assert sorted(w["zustaende"]) == ["Offen", "Zu"] and len(w["zustaende"]["Offen"]) == 2


def test_pruefpunkt_ton_beilage(ws, tmp_path):
    from core.dienste import ton, ton_clip
    p, b, m, n, vd, knall, motor = _modell(tmp_path)
    # ohne ton.json: kein Punkt
    assert _punkt(p, vd) == []
    # gültig, Töne noch nicht abgenommen → Hinweis (gelb)
    ton_clip.ton_an_clip(p, b, m, ton=knall, clip="Oeffnen", zeit_s=0.5, id="k")
    _zustands_toene(p, b, m, knall, motor)
    [pk] = _punkt(p, vd)
    assert pk["ok"] is None and "noch nicht abgenommen" in pk["text"] and "Tür knallt" in pk["text"], pk
    assert "4 Ton-Ereignisse (1 am Clip, 3 am Zustand)" in pk["text"]
    # abgenommen → grün
    _abnehmen(p, knall)
    _abnehmen(p, motor)
    [pk] = _punkt(p, vd)
    assert pk["ok"] is True, pk
    # Ton-Objekt gibt es nicht mehr → Hinweis
    fremd = dict(ton_clip.lesen(vd)["ereignisse"][0], id="fremd", ton="ton:gibt_es_nicht")
    ton_clip.ton_an_clip(p, b, m, ereignisse=[fremd])
    [pk] = _punkt(p, vd)
    assert pk["ok"] is None and "gibt_es_nicht" in pk["text"]
    ton_clip.ton_an_clip(p, b, m, entfernen=["fremd"])
    # Zeitpunkt außerhalb des Clips, Clip bzw. Zustand fehlt → Fehler (rot)
    beil = vd / "beilagen" / "ton.json"
    gut = json.loads(beil.read_text())
    for aenderung, erwartet in (({"zeit_s": 5.0}, "außerhalb des Clips"),
                                ({"clip": "Schliessen"}, "Clip „Schliessen“"),):
        d = json.loads(json.dumps(gut))
        d["ereignisse"][0].update(aenderung)
        beil.write_text(json.dumps(d))
        [pk] = _punkt(p, vd)
        assert pk["ok"] is False and erwartet in pk["text"], pk
    d = json.loads(json.dumps(gut))
    d["ereignisse"][1]["zustand"] = "Kaputt"
    beil.write_text(json.dumps(d))
    [pk] = _punkt(p, vd)
    assert pk["ok"] is False and "Zustand „Kaputt“" in pk["text"]
    # unbekannter Knoten: nur Hinweis
    d = json.loads(json.dumps(gut))
    d["ereignisse"][0]["knoten"] = "Wurzel/Gibtsnicht"
    beil.write_text(json.dumps(d))
    [pk] = _punkt(p, vd)
    assert pk["ok"] is None and "Gibtsnicht" in pk["text"]
    # Format: falsche Art, kaputtes JSON
    d = json.loads(json.dumps(gut))
    d["ereignisse"][0]["art"] = "laut"
    beil.write_text(json.dumps(d))
    [pk] = _punkt(p, vd)
    assert pk["ok"] is False and pk["text"].startswith("Format:") and "art" in pk["text"]
    beil.write_text("{kaputt")
    [pk] = _punkt(p, vd)
    assert pk["ok"] is False and "kein gültiges JSON" in pk["text"]
    # wieder gut
    beil.write_text(json.dumps(gut))
    assert _punkt(p, vd)[0]["ok"] is True
    assert ton.lade(p, motor)["bezug"]["zustand"] == "Offen"


def test_hinweis_abgenommen_kern(ws, tmp_path):
    from core.dienste import ton_clip
    p, b, m, n, vd, knall, motor = _modell(tmp_path, status="abgenommen")
    assert ton_clip.hinweis_abgenommen(vd) == ton_clip.HINWEIS_ABGENOMMEN
    assert ton_clip.hinweis_abgenommen(None) == ""
    r = ton_clip.ton_an_clip(p, b, m, ton=knall, clip="Oeffnen", zeit_s=0.2, nur_pruefen=True)
    assert ton_clip.HINWEIS_ABGENOMMEN not in r["warnungen"]          # die Live-Ampel bleibt grün
    r = ton_clip.ton_an_clip(p, b, m, ton=knall, clip="Oeffnen", zeit_s=0.2)
    assert r["geschrieben"] and ton_clip.HINWEIS_ABGENOMMEN in r["warnungen"]


# ---------------------------------------------------------------------------------------------- Wiedergabe
def _engine(tmp_path, ausgabe=False):
    from app.ui.clip_ton import ClipTon
    from core.dienste import ton_clip
    p, b, m, n, vd, knall, motor = _modell(tmp_path)
    _zustands_toene(p, b, m, knall, motor)
    ton_clip.ton_an_clip(p, b, m, ton=knall, clip="Oeffnen", zeit_s=0.5, id="clip_knall")
    a = _FakeAnsicht()
    ct = ClipTon(a, ausgabe=ausgabe)
    ct.laden(p, b, m, n)
    return a, ct


ZU = {"id": "ruhe", "name": "Zu", "art": "ruhe"}
OFFEN = {"id": "datei:1", "name": "Offen", "art": "clip"}


def test_zustand_wechsel_stumm(ws, tmp_path):
    a, ct = _engine(tmp_path)
    assert ct.zustand_anzahl() == {"Offen": 2, "Zu": 1} and ct.hat_toene()
    ct.zustand_merken("leiste", ZU)
    assert ct.zustand_wechsel("leiste", ZU) == []                      # gleicher Zustand: nichts
    erg = ct.zustand_wechsel("leiste", OFFEN)
    assert [x["id"] for x in erg] == ["auf_knall", "motor_an"] and erg[0]["aktion"] == "spielen"
    assert erg[1]["aktion"] == "schleife_an" and ct.laeuft_zustand() == ["motor"]
    assert ct.zustand_wechsel("leiste", OFFEN) == []                   # noch einmal: nichts
    # ein Clip (Abspielen, Pause, anderer Clip) stoppt den Dauerbetrieb nicht
    _stand(a, "Oeffnen", 0.0)
    _stand(a, "Oeffnen", 0.6)
    _stand(a, "Oeffnen", 0.7, laeuft=False)
    assert ct.laeuft_zustand() == ["motor"] and "clip_knall" in [x["id"] for x in ct.protokoll]
    # zurück auf Zu: Schleife aus, Knall
    erg = ct.zustand_wechsel("leiste", ZU)
    assert [x["id"] for x in erg] == ["zu_knall"] and ct.laeuft_zustand() == []
    # Prüfstand-Zustand als Name; Ende der Quelle beendet ihre Schleifen
    ct.zustand_wechsel("pruefstand", "offen")
    assert ct.laeuft_zustand() == ["motor"]
    ct.zustand_ende("pruefstand")
    assert ct.laeuft_zustand() == []
    # stumm: protokolliert, aber nichts klingt, keine Schleife
    ct.stumm = True
    erg = ct.zustand_wechsel("leiste", OFFEN)
    assert erg and all(x["stumm"] for x in erg) and ct.laeuft_zustand() == []
    ct.stumm = False
    # neues Laden setzt alles zurück (Laden ist kein Umschalten)
    ct.zustand_wechsel("leiste", ZU)
    ct.zustand_wechsel("leiste", OFFEN)
    ct.neu_laden()
    assert ct.laeuft_zustand() == [] and ct._z_stand == {}


def test_zustand_mit_spieler_attrappe(ws, tmp_path, monkeypatch):
    import app.ui.ton.spieler as sp_mod
    monkeypatch.setattr(sp_mod, "Spieler", _FakeSpieler)
    monkeypatch.setattr("app.merker.setze", lambda *_a, **_k: None)
    _FakeSpieler.alle = []
    a, ct = _engine(tmp_path, ausgabe=True)
    ct.stumm = False
    ct.zustand_merken("leiste", ZU)
    ct.zustand_wechsel("leiste", OFFEN)
    einmal = [s for s in _FakeSpieler.alle if not s.schleife]
    schleife = [s for s in _FakeSpieler.alle if s.schleife]
    assert len(einmal) == 1 and einmal[0].an and len(schleife) == 1 and schleife[0].an
    # Clip-Pause lässt den Zustandston weiterlaufen
    _stand(a, "Oeffnen", 0.0)
    _stand(a, "Oeffnen", 0.2, laeuft=False)
    assert schleife[0].an
    # 🔇 beendet alles
    ct.stumm_setzen(True)
    assert not schleife[0].an and not einmal[0].an
    n = len(_FakeSpieler.alle)
    ct.zustand_wechsel("leiste", ZU)
    assert len(_FakeSpieler.alle) == n


# ---------------------------------------------------------------------------------------------- 3D-Ansicht
def _seite(fenster, tmp_path, status="abnahme"):
    p, b, m, n, vd, knall, motor = _modell(tmp_path, status)
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.neu()
    warte(sek=0.3)
    return s, (p, b, m, n, vd, knall, motor)


def test_ansicht_zustand_umschalten_spielt(fenster, tmp_path):  # noqa: F811
    s, (p, b, m, n, vd, knall, motor) = _seite(fenster, tmp_path)
    _zustands_toene(p, b, m, knall, motor)
    s.neu()
    warte(sek=0.3)
    ct = s.clip_ton
    ct.stumm_setzen(False)
    assert [z["name"] for z in s.zustaende()] == ["Zu", "Offen"]
    assert ct.protokoll == []                                         # Laden spielt nichts
    assert s.ton_knoepfe.b_stumm.isVisible()                          # Version hat Töne (hier nur am Zustand)
    offen = next(z["id"] for z in s.zustaende() if z["name"] == "Offen")
    assert s.zustand_waehlen(offen)
    assert [x["id"] for x in ct.protokoll] == ["auf_knall", "motor_an"] and ct.laeuft_zustand() == ["motor"]
    assert s.zustand_waehlen("ruhe")
    assert ct.protokoll[-1]["id"] == "zu_knall" and ct.laeuft_zustand() == []
    # Prüfstand: Öffnen spielt nichts, der Grundzustand noch einmal auch nicht; Schließen beendet seine Schleifen
    n0 = len(ct.protokoll)
    assert s.pruefstand_starten() is not False and s.pruefstand_offen()
    s.pruefstand.zustand_waehlen(s.pruefstand.grund())
    assert len(ct.protokoll) == n0
    ct.zustand_wechsel("pruefstand", "offen")                        # wie ein Schadenszustand mit Ton
    assert ct.laeuft_zustand() == ["motor"]
    s._bewegung_ende()
    assert not s.pruefstand_offen() and ct.laeuft_zustand() == []
    # Seitenwechsel stoppt auch Zustandstöne
    s.zustand_waehlen(offen)
    assert ct.laeuft_zustand() == ["motor"]
    fenster.zeige("auftraege")
    warte(sek=0.2)
    assert ct.laeuft_zustand() == []


def test_dialog_hinweis_abgenommen(fenster, tmp_path):  # noqa: F811
    s, (p, b, m, n, vd, knall, motor) = _seite(fenster, tmp_path, status="abgenommen")
    from core.dienste import ton_clip
    tk = s.ton_knoepfe
    d = tk.dialog()
    assert not d.hinweis.isHidden() and "nächsten Bereitstellung" in d.hinweis.text()
    assert d.ampel_stufe == "gruen"
    meldungen = []
    s._meld = lambda text, ok=True: meldungen.append((text, ok))
    d._pruefen()
    assert d.ergebnis and ton_clip.HINWEIS_ABGENOMMEN in d.ergebnis["warnungen"]
    tk.nach_dialog(d)
    assert meldungen and meldungen[-1][1] is True and "Hinweis" not in meldungen[-1][0]
    # nicht abgenommen: kein Hinweis
    (vd / "manifest.json").write_text(json.dumps({"modell": m, "version": n, "status": "abnahme"}))
    d2 = tk.dialog()
    assert d2.hinweis.isHidden()


# ---------------------------------------------------------------------------------------------- faster-whisper
def _transcribe_aufrufe():
    """Alle Aufrufe ``….transcribe(…)`` in app/ und core/ – (Datei, erstes Argument als Quelltext)."""
    out = []
    for f in list((PROG / "app").rglob("*.py")) + list((PROG / "core").rglob("*.py")) + [PROG / "main.py"]:
        if "__pycache__" in f.parts:
            continue
        baum = ast.parse(f.read_text(encoding="utf-8"))
        for k in ast.walk(baum):
            if isinstance(k, ast.Call) and isinstance(k.func, ast.Attribute) and k.func.attr == "transcribe":
                arg = k.args[0] if k.args else next((kw.value for kw in k.keywords if kw.arg == "audio"), None)
                out.append((f.relative_to(PROG).as_posix(), ast.unparse(arg) if arg is not None else ""))
    return out


def test_transcribe_nur_mit_audiodaten():
    """faster-whisper bricht mit der PyAV-Version der App-venv beim Öffnen von Dateipfaden ab. Darum bekommt
    ``transcribe`` überall ein numpy-Array (Variable ``audio``), nie einen Pfad oder Text."""
    aufrufe = _transcribe_aufrufe()
    assert aufrufe, "keine transcribe-Aufrufe gefunden – Test anpassen"
    for datei, arg in aufrufe:
        assert arg == "audio", f"{datei}: transcribe({arg}) – bitte Audiodaten (numpy) übergeben, keinen Pfad"


def test_transkribieren_uebergibt_array(ws, tmp_path):
    """Stub statt Whisper: ``ton.transkribieren`` liest die WAV selbst und gibt ein float-Array mit 16 kHz weiter."""
    import numpy as np

    from core.dienste import ton
    gesehen = []

    class _Seg:
        text = " hallo welt "

    class _Modell:
        def transcribe(self, audio, **kw):
            gesehen.append(audio)
            assert isinstance(audio, np.ndarray) and audio.ndim == 1, type(audio)
            return [_Seg()], None

    class _Diktat:
        _modell = _Modell()

        def modell_laden(self):
            pass

    wav = _sinus(tmp_path / "satz.wav", 0.5, 220)
    assert ton.transkribieren(wav, diktat=_Diktat()) == "hallo welt"
    assert len(gesehen) == 1 and abs(len(gesehen[0]) - 8000) < 200          # 0,5 s bei 16 kHz


def test_diktat_uebergibt_array():
    import numpy as np

    from core.motoren.diktat import Diktat
    gesehen = []

    class _Modell:
        def transcribe(self, audio, **kw):
            gesehen.append(audio)
            return [], None

    class _Strom:
        def stop(self):
            pass

        def close(self):
            pass

    dk = Diktat.__new__(Diktat)
    dk._modell = _Modell()
    dk._strom = _Strom()
    dk._teile = [np.zeros((16000, 1), dtype="float32")]
    dk.modell_laden = lambda: None
    assert dk.stop() == ""
    assert len(gesehen) == 1 and isinstance(gesehen[0], np.ndarray) and gesehen[0].shape == (16000,)


# ---------------------------------------------------------------------------------------------- Repo
def test_repo_sauber():
    """Geänderte Dateien: keine absoluten Nutzerpfade, keine E-Mails, keine Tondateien im Programmordner."""
    dateien = [PROG / "app/ui/clip_ton.py", PROG / "core/dienste/ton_clip.py", PROG / "tests/test_au5.py",
               PROG / "core/dienste/versionen.py", PROG / "app/ui/ansicht_3d.py"]
    pfad = re.compile(r"/(home|media|Users)/[A-Za-z0-9_.-]+/")
    mail = re.compile(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}")
    for f in dateien:
        t = f.read_text(encoding="utf-8")
        assert not pfad.search(t), f
        assert not mail.search(t), f
    endungen = {".wav", ".ogg", ".mp3", ".flac", ".opus", ".m4a"}
    assert not [p for p in PROG.rglob("*") if p.suffix.lower() in endungen and ".git" not in p.parts
                and "__pycache__" not in p.parts]
