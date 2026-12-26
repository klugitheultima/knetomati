"""CL1: Markieren in jeder Pose (geskinnte Figur, Clip + Zeit werden mit der Markierung gespeichert und beim Sprung
wiederhergestellt) und eine übersichtliche Liste statt abgeschnittener Chips bei vielen Zuständen/Clips.
Offscreen, nur neutrale Demodaten."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QSizePolicy

from tests.test_gui import _auswahl, fenster, warte, ws  # noqa: F401


# ---------------------------------------------------------------------------------------------- Demo-Figur
def figur_viele_clips(pfad: Path) -> Path:
    """Säule (2 m hoch, Skin an „Becken“/„Oberkoerper“) mit acht Clips. „liegen“ kippt das Becken um −90° um z:
    danach liegt die Figur entlang +x – weit außerhalb ihrer Ruhe-Hülle (x ±0,2 m)."""
    from tests import demo_glb
    b = demo_glb._Bau()
    v, joints, weights = [], [], []
    for y in (0.0, 0.5, 1.0, 1.5, 2.0):
        for x, z in ((-0.2, -0.2), (0.2, -0.2), (0.2, 0.2), (-0.2, 0.2)):
            v.append((x, y, z))
            joints.append((1 if y >= 1.0 else 0, 0, 0, 0))
            weights.append((1.0, 0.0, 0.0, 0.0))
    idx = []
    for r in range(4):
        for k in range(4):
            a, c = r * 4 + k, r * 4 + (k + 1) % 4
            idx += [a, c, a + 4, c, c + 4, a + 4]
    idx += [0, 2, 1, 0, 3, 2, 16, 17, 18, 16, 18, 19]
    p = b.daten("3f", v, "VEC3", 5126, True)
    jj = b.daten("4H", joints, "VEC4", 5123)
    ww = b.daten("4f", weights, "VEC4", 5126)
    ii = b.daten("H", idx, "SCALAR", 5123)
    ibm = b.daten("16f", [[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1],
                          [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, -1, 0, 1]], "MAT4", 5126)
    q = demo_glb._quat
    anims = []

    def clip(name, knoten, keys, dauer=1.0):
        t = b.daten("f", [dauer * i / (len(keys) - 1) for i in range(len(keys))], "SCALAR", 5126, True)
        r = b.daten("4f", keys, "VEC4", 5126)
        anims.append({"name": name, "samplers": [{"input": t, "output": r}],
                      "channels": [{"sampler": 0, "target": {"node": knoten, "path": "rotation"}}]})
    clip("liegen", 0, [q((0, 0, 1), 0), q((0, 0, 1), -90)])
    for i, name in enumerate(["gehen", "gehen_alt", "gehen_last", "stehen_a", "stehen_b", "winken", "zeigen"]):
        w = 10 + 5 * i
        clip(name, 0, [q((1, 0, 0), 0), q((1, 0, 0), w), q((1, 0, 0), 0)])     # Becken neigen: Oberkörper wandert mit
    nodes = [{"name": "Becken", "children": [1]}, {"name": "Oberkoerper", "translation": [0, 1, 0]},
             {"name": "Koerper", "mesh": 0, "skin": 0}, {"name": "Rig", "children": [0, 2]}]
    meshes = [{"primitives": [{"attributes": {"POSITION": p, "JOINTS_0": jj, "WEIGHTS_0": ww}, "indices": ii, "material": 0}]}]
    b.schreiben(pfad, {"scene": 0, "scenes": [{"nodes": [3]}], "nodes": nodes, "meshes": meshes,
                       "skins": [{"joints": [0, 1], "inverseBindMatrices": ibm}], "animations": anims})
    return Path(pfad)


# ---------------------------------------------------------------------------------------------- Gruppen (ohne Qt)
def test_gruppen_nach_namensanfang_ruhe_vorn_rest_unter_weitere():
    from app.ui.listenwahl import gruppieren, schoen, viele
    e = [{"text": "Ruhe", "fest": True}, {"text": "Idle_Look"}, {"text": "Walk_Fast"}, {"text": "Idle_Breathe"},
         {"text": "Walk_Slow"}, {"text": "Jump"}, {"text": "WalkBack"}, {"text": "Dance"}]
    g = gruppieren(e)
    assert g[0] == ("", [0])
    assert ("Idle (2)", [1, 3]) in g and ("Walk (3)", [2, 4, 6]) in g      # CamelCase „WalkBack“ gehört zu Walk
    assert g[-1] == ("Weitere (2)", [5, 7])
    # gar keine gemeinsamen Anfänge: keine Überschriften
    assert gruppieren([{"text": "auf"}, {"text": "zu"}]) == [("", [0, 1])]
    # Schlüssel (Clipname) zählt vor dem Anzeigetext
    g2 = gruppieren([{"text": "Gehen (Mitte)", "schluessel": "gehen"}, {"text": "Gehen alt (Mitte)", "schluessel": "gehen_alt"}])
    assert g2 == [("Gehen (2)", [0, 1])]
    assert schoen("gehen_alt") == "Gehen alt" and not viele(6) and viele(7)


# ---------------------------------------------------------------------------------------------- Listenwahl (Qt)
def test_listenwahl_volle_namen_blaettern_suche_und_tasten(fenster):
    from app.ui.listenwahl import SUCHE_AB, ListenWahl
    namen = ["Ruhe"] + [f"Sehr langer Zustandsname Nummer {i} (Mitte der Schleife)" for i in range(1, 9)]
    w = ListenWahl([{"text": t, "fest": i == 0} for i, t in enumerate(namen)], 0, "Zustand wählen", "test_liste")
    w.setParent(fenster)
    w.resize(260, 34)
    w.show()
    gemeldet = []
    w.geaendert.connect(gemeldet.append)
    assert w.index() == 0 and w.text() == "Ruhe"
    w.b_vor.click()
    assert w.index() == 1 and gemeldet == [1]
    assert namen[1] in w.knopf.text() and "…" not in w.knopf.text()           # voller Name, kein „…“
    assert w.knopf.sizePolicy().horizontalPolicy() == QSizePolicy.Minimum          # im Layout nie schmaler als der Name
    w.b_zurueck.click()
    w.b_zurueck.click()                                                         # rundum: vom ersten zum letzten
    assert w.index() == len(namen) - 1
    w.setze(2)                                                                   # still (wie Segment.setze)
    assert w.index() == 2 and gemeldet[-1] == len(namen) - 1
    # Pfeiltasten am Knopf
    w.knopf.setFocus()
    QTest.keyClick(w.knopf, Qt.Key_Right)
    assert w.index() == 3
    QTest.keyClick(w.knopf, Qt.Key_Left)
    assert w.index() == 2
    # Liste: wenige Einträge ohne Suchfeld; aktiver Eintrag hervorgehoben und gewählt
    w.oeffnen()
    warte(sek=0.1)
    assert w.offen() and len(namen) < SUCHE_AB and not w.liste.suche.isVisible()
    assert w.liste.liste.currentItem().data(Qt.UserRole) == 2
    lab = w.liste.liste.itemWidget(w.liste.liste.currentItem())
    assert "●" in lab.text() and namen[2] in lab.text() and lab.wordWrap()
    w.liste._aktiviert(w.liste._items[5])
    assert not w.offen() and w.index() == 5 and gemeldet[-1] == 5
    # viele Einträge: Suchfeld filtert, Gruppenüberschriften verschwinden mit
    viele = ["Ruhe"] + [f"{a}_{i}" for a in ("idle", "walk", "run") for i in range(6)]
    w2 = ListenWahl([{"text": t, "fest": i == 0} for i, t in enumerate(viele)], 0, "Clip", "test_liste2")
    w2.setParent(fenster)
    w2.show()
    w2.oeffnen()
    warte(sek=0.1)
    assert w2.liste.suche.isVisible()
    w2.liste.suche.setText("walk_3")
    assert w2.liste.sichtbare() == [viele.index("walk_3")]
    kopf_sichtbar = [k for k, _ix in w2.liste._kopf if not k.isHidden()]
    assert len(kopf_sichtbar) == 1
    QTest.keyClick(w2.liste.suche, Qt.Key_Return)
    assert w2.index() == viele.index("walk_3") and not w2.offen()


# ---------------------------------------------------------------------------------------------- Clip-Leiste: Pose
class _FakeAnsicht(QObject):
    clip_stand = Signal(dict)
    zustand_stand = Signal(dict)

    def __init__(self):
        super().__init__()
        self.rufe = []

    def __getattr__(self, name):
        if name.startswith(("clip_", "zustand_")):
            return lambda *a: self.rufe.append((name, a))
        raise AttributeError(name)


def test_clipleiste_pose_aus_angehaltener_stelle_und_an_stelle(fenster):
    from app.ui.clipleiste import ClipLeiste
    a = _FakeAnsicht()
    cl = ClipLeiste(a)
    clips = [{"name": n, "dauer": 1.0} for n in ("gehen", "gehen_alt", "rennen")]
    cl.setze({"clips": clips, "zustaende": []})
    assert cl.wahl_liste is None and not cl.wahl.isHidden()                     # wenige Clips: Ausklappfeld wie bisher
    assert cl.pose() is None
    meldungen = []
    cl.pose_geaendert.connect(lambda: meldungen.append(cl.pose()))
    # angehalten bei 0,8 s
    a.clip_stand.emit({"name": "gehen_alt", "zeit": 0.8, "dauer": 1.0, "laeuft": False})
    p = cl.pose()
    assert p == {"art": "clip", "clip": "gehen_alt", "zeit": 0.8, "quelle": "clip", "name": "Gehen alt @ 0,8 s"}
    assert meldungen and meldungen[-1] == p
    # läuft: nur eine Meldung, nicht je Bild
    n = len(meldungen)
    for t in (0.1, 0.2, 0.3):
        a.clip_stand.emit({"name": "gehen", "zeit": t, "dauer": 1.0, "laeuft": True})
    assert len(meldungen) == n + 1
    # einmal durchgelaufen (Ende): es gilt wieder der Zustand
    a.clip_stand.emit({"name": "gehen", "zeit": 1.0, "dauer": 1.0, "laeuft": False, "ende": True})
    assert cl.pose() is None
    # Sprung: Clip wählen und an der Stelle anhalten
    a.rufe.clear()
    assert cl.an_stelle("rennen", 0.35)
    assert ("clip_zeit", (0.35, "rennen")) in a.rufe and cl.eintrag()["name"] == "rennen"
    assert cl.pose()["name"] == "Rennen @ 0,3 s" or cl.pose()["name"] == "Rennen @ 0,4 s"
    assert cl.pose()["zeit"] == 0.35
    assert not cl.an_stelle("gibtsnicht", 0.2)
    # Vergleich: keine Clip-Pose
    cl.vergleich(True)
    assert cl.pose() is None
    cl.vergleich(False)
    # viele Clips: Liste statt Ausklappfeld, beide bleiben synchron
    cl.setze({"clips": [{"name": f"clip_{i}", "dauer": 2.0} for i in range(9)], "zustaende": []})
    assert cl.wahl_liste is not None and cl.wahl.isHidden()
    a.rufe.clear()
    cl.wahl_liste.b_vor.click()
    assert cl.wahl.currentIndex() == 1 and ("clip_spielen", ("clip_1",)) in a.rufe
    cl.wahl.setCurrentIndex(4)
    assert cl.wahl_liste.index() == 4
    cl.deleteLater()


def test_gleich_beachtet_die_zeit_bei_clip_stellen():
    from core.dienste import zustaende
    a = {"art": "clip", "clip": "gehen", "zeit": 0.8}
    assert zustaende.gleich(a, {"art": "clip", "clip": "gehen", "zeit": 0.801})
    assert not zustaende.gleich(a, {"art": "clip", "clip": "gehen", "zeit": 0.5})
    assert not zustaende.gleich(a, {"art": "clip", "clip": "gehen", "zeit": 0.5, "stelle": "mitte"})
    m = {"id": "clip:gehen:mitte", "art": "clip", "clip": "gehen", "zeit": 0.5, "stelle": "mitte"}
    assert zustaende.gleich(m, dict(m)) and zustaende.gleich(None, None) and not zustaende.gleich(a, None)


# ---------------------------------------------------------------------------------------------- 3D-Seite
def _figur_zeigen(fenster, ws):
    pid, b, m, n, vd = _auswahl(fenster, ws)
    figur_viele_clips(vd / "modell.glb")
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.neu()
    warte(sek=0.3)
    return pid, b, m, n, vd, s


def test_viele_zustaende_als_liste_wenige_als_chips(fenster, ws):
    from app.ui.bausteine import Segment
    from app.ui.listenwahl import ListenWahl
    pid, b, m, n, vd, s = _figur_zeigen(fenster, ws)
    zs = s.zustaende()
    assert len(zs) >= 7
    assert isinstance(s.zustand_segment, ListenWahl) and not s.zustand_leiste.isHidden()
    assert s.clipleiste.wahl_liste is not None and s.clipleiste.wahl.isHidden()
    # Blättern stellt den Zustand ein; Chip-Logik (setze) zieht beim Wählen von außen mit
    s.zustand_segment.b_vor.click()
    assert s.zustand()["id"] == zs[1]["id"]
    s.zustand_waehlen(zs[3]["id"], weich=False)
    assert s.zustand_segment.index() == 3 and zs[3]["name"] in s.zustand_segment.knopf.text()
    # Liste: Ruhe vorn, Gruppen nach Namensanfang
    s.zustand_segment.oeffnen()
    warte(sek=0.1)
    titel = [w.itemWidget(k).text() for k, _ix in s.zustand_segment.liste._kopf for w in [s.zustand_segment.liste.liste]]
    assert any(t.startswith("Gehen (3)") for t in titel) and any(t.startswith("Stehen (2)") for t in titel)
    s.zustand_segment.liste.hide()
    # wenige Zustände (Demo-Klappwand): Chips wie bisher
    from tests import demo_glb
    demo_glb.klappwand(vd / "modell.glb")
    s.neu()
    warte(sek=0.3)
    assert isinstance(s.zustand_segment, Segment) and s.clipleiste.wahl_liste is None


def test_markieren_in_clip_pose_speichert_clip_und_zeit_und_springt_zurueck(fenster, ws):
    from core.dienste import chat, versionen
    pid, b, m, n, vd, s = _figur_zeigen(fenster, ws)
    cl = s.clipleiste
    rufe = []
    s.ansicht.clip_zeit = lambda t, name=None: rufe.append(("zeit", t, name))
    s.ansicht.clip_pause = lambda p: rufe.append(("pause", p))
    # Clip „gehen“ läuft – „Markieren“ hält ihn an
    cl.waehle("gehen")
    cl._clip_stand({"name": "gehen", "zeit": 0.3, "dauer": 1.0, "laeuft": True})
    cl._play_knopf(True)
    s.b_markieren.setChecked(True)
    assert ("pause", True) in rufe and not cl.laeuft()
    cl._clip_stand({"name": "gehen", "zeit": 0.8, "dauer": 1.0, "laeuft": False})
    assert s.markier_pose()["name"] == "Gehen @ 0,8 s"
    # Klick aufs Modell merkt die Pose sofort (auch wenn der Regler danach weiterbewegt wird)
    s._markiert([0.1, 1.2, 0.2], {"pos": [2, 2, 3], "ziel": [0, 1, 0]})
    cl._clip_stand({"name": "gehen", "zeit": 0.2, "dauer": 1.0, "laeuft": False})
    s.neu_text.setText("Hier knickt die Jacke")
    s._marke_anlegen()
    mk = versionen.markierungen_lesen(vd)[-1]
    assert mk["pose"] == {"name": "Gehen @ 0,8 s", "art": "clip", "clip": "gehen", "zeit": 0.8, "quelle": "clip"}
    # Wunschliste zeigt „in: Gehen @ 0,8 s“
    texte = [lab.text() for lab in s.findChildren(QLabel)]
    assert any(t == "◐ in: Gehen @ 0,8 s" for t in texte)
    # Sprung (Wunschliste/Prüfliste): Clip an genau der Stelle, Kamera der Markierung
    cl.stopp(still=True)
    s.zustand_waehlen("ruhe", weich=False)
    rufe.clear()
    kam = []
    s.ansicht.kamera_setzen = lambda pos, ziel: kam.append((pos, ziel))
    s._springe(mk)
    assert ("zeit", 0.8, "gehen") in rufe and cl.eintrag()["name"] == "gehen"
    assert s.markier_pose()["zeit"] == 0.8 and kam[-1] == ([2, 2, 3], [0, 1, 0])
    # Chat: der Wunsch trägt die Pose, „Zur Stelle“ aus dem Chat springt nach dem Laden genauso
    from app.ui import entscheidung
    entscheidung.wuensche_in_chat(fenster.kontext, "ki", wuensche={"marken": [mk], "frei": ""})
    nachricht = [x for x in chat.lesen(pid) if x.get("art") == "wunsch"][-1]
    assert nachricht["pose"]["name"] == "Gehen @ 0,8 s" and nachricht["pose"]["zeit"] == 0.8
    cl.stopp(still=True)
    rufe.clear()
    gesprungen = []
    s.zu_markierung = (lambda alt: (lambda nr: (gesprungen.append(nr), alt(nr))))(s.zu_markierung)
    fenster.chat_modell_oeffnen({**nachricht["bezug"]})
    assert gesprungen == [mk["nr"]]
    s._sprung_jetzt()                                   # (sonst nach dem Laden bzw. spätestens nach 4 s)
    assert ("zeit", 0.8, "gehen") in rufe


def test_raycast_trifft_die_gezeigte_pose_nicht_die_ruhepose(fenster, ws):
    """Der eigentliche Fehler: in „liegen“ fiel der Strahl an allem außerhalb der Ruhe-Hülle vorbei."""
    pid, b, m, n, vd, s = _figur_zeigen(fenster, ws)
    a3 = s.ansicht
    assert warte(lambda: a3.hat_webgl() is not None, 15)
    if not a3.hat_webgl():
        pytest.skip("WebGL nicht verfügbar")
    geladen = []
    a3.geladen.connect(geladen.append)
    s.neu()
    assert warte(lambda: geladen, 15)
    warte(sek=0.3)

    def js(code):
        r = []
        a3.js_wert(code, r.append)
        warte(lambda: r, 5)
        return r[0] if r else None
    liegen = next(z for z in s.zustaende() if z.get("clip") == "liegen")
    s.zustand_waehlen(liegen["id"], weich=False)
    warte(sek=0.3)
    probe = json.loads(js("JSON.stringify(viewer.zustandProbe('Oberkoerper'))"))
    assert probe["pos"][0] > 0.9 and abs(probe["pos"][1]) < 0.1                # liegt entlang +x
    treffer = []
    a3.markiert.connect(lambda p, kam: treffer.append(p))
    s.b_markieren.setChecked(True)
    for ziel in ([1.5, 0.0, 0.0], [0.0, 1.5, 0.0]):                           # liegender Körper bzw. leere Ruhe-Stelle
        a3.kamera_setzen([ziel[0], ziel[1], 6.0], ziel)
        warte(sek=0.3)
        js("(()=>{const c=document.querySelector('canvas');const r=c.getBoundingClientRect();"
           "const o={clientX:r.left+r.width/2,clientY:r.top+r.height/2,button:0,bubbles:true};"
           "c.dispatchEvent(new PointerEvent('pointerdown',o));c.dispatchEvent(new PointerEvent('pointerup',o));return 1})()")
        warte(lambda: bool(treffer), 1.5)
        if ziel[0] > 1:
            assert treffer, "Klick auf die liegende Figur trifft nicht"
            assert abs(treffer[0][0] - 1.5) < 0.05 and abs(treffer[0][1]) < 0.05 and abs(abs(treffer[0][2]) - 0.2) < 0.05
            treffer.clear()
            s.neu_box.hide()
        else:
            assert not treffer, "Klick ins Leere (wo die Figur in Ruhe stünde) darf nichts treffen"
