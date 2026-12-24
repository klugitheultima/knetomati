"""UI1: Hover-Karte, Werkbank (Werkzeugleiste, Pipette, Markierung löschen), Ansichtswürfel, Versionsleiste, Entscheiden, Seed/Budget."""

from __future__ import annotations

import json

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent
from PySide6.QtTest import QTest

from tests.test_gui import (_auswahl, _doppelklick, _klick, _zweites_modell, fenster, glb_wuerfel,  # noqa: F401
                            modell_mit_version, png, warte, ws)
from tests.test_werkbank import canvas_mit_bild, werkbank  # noqa: F401


def maus(c, typ, p, taste=Qt.LeftButton, mods=Qt.NoModifier, tasten=None):
    tasten = taste if tasten is None else tasten
    return QMouseEvent(typ, p, p, taste, tasten, mods)


# ---------------------------------------------------------------- Hover-Karte
def test_hover_karte_zeigt_titel_text_kuerzel(fenster):
    from app.ui import hovercard
    from app.ui.bausteine import knopf
    b = knopf("🖌️ Pinsel", None, tip=("Pinsel", "Malt Farbe ins Bild.", "B", "Mehr dazu."))
    b.setParent(fenster)
    b.move(300, 300)
    b.show()
    assert b.property("hk_titel") == "Pinsel" and b.toolTip() == ""          # eigene Karte, kein Standard-Tooltip
    v = hovercard.installieren()
    hovercard.setze_ausfuehrlich(False)
    v.zeige(b, "Pinsel", "Malt Farbe ins Bild.", "B", "Mehr dazu.")
    k = v.karte
    assert k.isVisible() and k.titel.text() == "Pinsel" and k.text.text() == "Malt Farbe ins Bild." and k.kuerzel.text() == "B"
    assert not k.mehr.isVisibleTo(k)                                          # kurz: ohne Zusatztext
    hovercard.setze_ausfuehrlich(True)
    v.zeige(b, "Pinsel", "Malt Farbe ins Bild.", "B", "Mehr dazu.")
    assert k.mehr.isVisibleTo(k) and k.mehr.text() == "Mehr dazu."
    hovercard.setze_ausfuehrlich(False)
    v.verstecke()
    assert not k.isVisible()


def test_hover_karte_kommt_nach_kurzer_verzoegerung_und_geht_beim_verlassen(fenster):
    from app.ui import hovercard
    from app.ui.bausteine import knopf
    b = knopf("Test", None, tip=("Test", "Erklärung."))
    b.setParent(fenster)
    b.move(200, 200)
    b.show()
    v = hovercard.installieren()
    QApplication_send(b, QEvent.Enter)
    assert not v.karte.isVisible()                                            # erst nach der Verzögerung
    v._ziel = b
    v._timer.timeout.emit()                                                    # (ohne echte Maus: Widget gilt als „unter der Maus“)
    QApplication_send(b, QEvent.Leave)
    assert not v.karte.isVisible()


def QApplication_send(w, typ):
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.sendEvent(w, QEvent(typ))


def test_erklaerungen_schalter_steuert_hilfe_karten(fenster):
    from app.ui import hovercard
    v = hovercard.installieren()
    assert fenster.pille_gpu.property("hk_schalter") is True
    assert v._inhalt(fenster.pille_gpu) is None                               # Schalter aus: keine Karte
    fenster.erkl.setChecked(True)
    assert hovercard.ist_ausfuehrlich() and v._inhalt(fenster.pille_gpu) is not None
    fenster.erkl.setChecked(False)


# ---------------------------------------------------------------- Werkbank
def test_werkzeugleiste_ohne_drehen_und_waehlbar(fenster, ws):
    wb, _ = werkbank(fenster, ws)
    assert set(wb.werkzeuge) == {"zuschneiden", "markieren", "pinsel", "radierer", "anpassen", "freistellen"}
    texte = [a.text() for a in wb.b_bild.menu().actions() if a.text()]
    assert any("drehen" in t.lower() for t in texte) and any("spiegeln" in t.lower() for t in texte)   # nur im Bild-Menü
    wb._werkzeug_klick("pinsel")
    assert wb.canvas.modus == "pinsel" and wb.opt_stapel.isVisibleTo(wb) and "Pinsel" in wb.opt_titel.text()
    assert "korrigierst" in wb.opt_hinweis.text()                              # erklärt, wozu der Pinsel gut ist
    wb._werkzeug_klick("pinsel")                                               # zweiter Klick legt das Werkzeug weg
    assert wb.canvas.modus == "schieben" and not wb.opt_stapel.isVisibleTo(wb)
    wb._werkzeug_klick("markieren")
    assert wb.opt_stapel.currentIndex() == 2 and wb.mark_text.isVisibleTo(wb)
    wb._werkzeug_klick("anpassen")
    assert wb.opt_stapel.currentIndex() == 4


def test_pinsel_farbe_sichtbar_und_pipette_nimmt_farbe_auf(fenster, ws):
    wb, _ = werkbank(fenster, ws)
    wb._modus("pinsel")
    assert wb.farbfeld.isVisibleTo(wb) and wb.b_pipette.isVisibleTo(wb)       # Farbe direkt beim Pinsel, nicht versteckt
    c = wb.canvas
    c.bild.setPixelColor(10, 10, QColor("#12ab34"))
    assert c.farbe_aufnehmen(10, 10, vom_werkzeug=False)
    assert c.pinsel_farbe.name() == "#12ab34" and wb.canvas.modus == "pinsel"
    assert "#12ab34" in wb.farbfeld.styleSheet()
    wb._modus("pipette")                                                       # Pipetten-Werkzeug: Klick, danach gleich wieder Pinsel
    c.bild.setPixelColor(20, 20, QColor("#ab1234"))
    assert c.farbe_aufnehmen(20, 20)
    assert wb.canvas.modus == "pinsel" and c.pinsel_farbe.name() == "#ab1234"
    c.bild.setPixelColor(30, 30, QColor(0, 0, 0, 0))
    assert not c.farbe_aufnehmen(30, 30) and c.pinsel_farbe.name() == "#ab1234"  # durchsichtig: nichts aufnehmen


def test_alt_klick_im_pinselmodus_nimmt_farbe_auf_statt_zu_malen():
    c = canvas_mit_bild("#336699", 200, 200)
    c.resize(400, 400)
    c.einpassen()
    c.setze_modus("pinsel")
    c.setze_pinsel(groesse=12, farbe=QColor("#ff0000"))
    aufgenommen = []
    c.farbe_aufgenommen.connect(lambda col, vw: aufgenommen.append((col.name(), vw)))
    p = QPointF(c.versatz.x() + 50 * c.zoom, c.versatz.y() + 50 * c.zoom)
    c.mousePressEvent(maus(c, QEvent.MouseButtonPress, p, mods=Qt.AltModifier))
    assert aufgenommen == [("#336699", False)] and c.pinsel_farbe.name() == "#336699"
    assert not c._undo and not c.bild_geaendert                                # nichts gemalt


def test_markierung_anklicken_und_loeschen(fenster, ws):
    wb, _ = werkbank(fenster, ws)
    c = wb.canvas
    wb._modus("markieren")
    c.markierungen = [{"rect": [20, 20, 60, 50], "text": "Kante", "form": "kreis", "erstellt": ""}]
    c.resize(500, 400)
    c.einpassen()
    mitte = c._zu_widget(__import__("PySide6.QtCore", fromlist=["QRectF"]).QRectF(20, 20, 60, 50)).center()
    c.mousePressEvent(maus(c, QEvent.MouseButtonPress, mitte))
    c.mouseReleaseEvent(maus(c, QEvent.MouseButtonRelease, mitte, tasten=Qt.NoButton))
    assert c.auswahl == 0 and wb.b_mark_loeschen.isEnabled() and wb.mark_text.text() == "Kante"
    c.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Delete, Qt.NoModifier))   # Entf löscht die angeklickte Markierung
    assert c.markierungen == [] and not wb.b_mark_loeschen.isEnabled()
    c.rueckgaengig()
    assert len(c.markierungen) == 1
    c.auswahl = 0                                                               # ✕ am Kreis
    kreuz = c._kreuz_rect(__import__("PySide6.QtCore", fromlist=["QRectF"]).QRectF(*c.markierungen[0]["rect"])).center()
    c.mousePressEvent(maus(c, QEvent.MouseButtonPress, kreuz))
    assert c.markierungen == []
    c.rueckgaengig()
    wb.canvas.auswahl = 0
    wb._markierung_gewaehlt(0)
    wb.b_mark_loeschen.click()                                                  # Knopf im Werkzeugfeld
    assert c.markierungen == []


def test_bild_verschieben_mit_mitteltaste_und_leertaste_zoom_mit_rad():
    c = canvas_mit_bild("#808080", 200, 200)
    c.resize(400, 400)
    c.einpassen()
    c.setze_modus("pinsel")                                                      # auch in einem Malwerkzeug
    v0 = QPointF(c.versatz)
    a, b = QPointF(100, 100), QPointF(140, 120)
    c.mousePressEvent(maus(c, QEvent.MouseButtonPress, a, taste=Qt.MiddleButton))
    c.mouseMoveEvent(maus(c, QEvent.MouseMove, b, taste=Qt.NoButton, tasten=Qt.MiddleButton))
    c.mouseReleaseEvent(maus(c, QEvent.MouseButtonRelease, b, taste=Qt.MiddleButton, tasten=Qt.NoButton))
    assert c.versatz == v0 + QPointF(40, 20) and not c._undo                     # verschoben, nicht gemalt
    v1 = QPointF(c.versatz)
    c.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.NoModifier))
    c.mousePressEvent(maus(c, QEvent.MouseButtonPress, a))
    c.mouseMoveEvent(maus(c, QEvent.MouseMove, b, tasten=Qt.LeftButton))
    c.mouseReleaseEvent(maus(c, QEvent.MouseButtonRelease, b, tasten=Qt.NoButton))
    c.keyReleaseEvent(QKeyEvent(QEvent.KeyRelease, Qt.Key_Space, Qt.NoModifier))
    assert c.versatz == v1 + QPointF(40, 20) and not c._undo
    z0 = c.zoom
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QWheelEvent
    c.wheelEvent(QWheelEvent(QPointF(200, 200), QPointF(200, 200), QPoint(0, 0), QPoint(0, 120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
    assert c.zoom > z0


def test_freistellen_zeigt_fortschritt_ueber_dem_bild(fenster, ws, monkeypatch):
    from core.motoren import gpu
    from tests.test_werkbank import FakeComfy, frei_vorbereiten
    monkeypatch.setattr(gpu, "fremde_prozesse", lambda *a, **k: [])
    wb, _ = frei_vorbereiten(fenster, ws, FakeComfy())
    wb._freistellen()
    assert wb._modus_name == "freistellen" and wb.frei_leiste.isVisibleTo(wb) and wb.canvas.beschaeftigt_text
    assert warte(lambda: wb._pfad is not None and "freigestellt" in wb._pfad.name, 8)
    assert not wb.canvas.beschaeftigt_text and not wb._frei_ticker.isActive()


# ---------------------------------------------------------------- 3D: Ansichtswürfel, rechte Taste
def _webgl_bereit(s):
    assert warte(lambda: s.ansicht.hat_webgl() is not None, 15)
    return s.ansicht.hat_webgl()


def test_ansichtswuerfel_klick_meldet_ansicht(fenster, ws):
    _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    if not _webgl_bereit(s):
        import pytest
        pytest.skip("kein WebGL")
    warte(sek=1.5)
    erhalten = []
    s.ansicht.ansicht_gewaehlt.connect(erhalten.append)
    s.ansicht.ansicht_setzen("oben")                                             # wie ein Klick auf die Oberseite
    assert warte(lambda: "oben" in erhalten, 5)
    # echter Klick auf den Würfel (Mitte = Vorderseite oder Nachbarseite, je nach Blick): irgendeine Ansicht muss gemeldet werden
    erhalten.clear()
    js = ("(()=>{const d=document.getElementById('wuerfel');const r=d.getBoundingClientRect();"
          "const o={clientX:r.left+r.width/2,clientY:r.top+r.height/2,button:0,bubbles:true,pointerId:1};"
          "d.dispatchEvent(new PointerEvent('pointerdown',o));d.dispatchEvent(new PointerEvent('pointerup',o));})()")
    s.ansicht.view().page().runJavaScript(js)
    assert warte(lambda: erhalten, 5) and erhalten[0] in ("vorne", "hinten", "links", "rechts", "oben", "unten")
    erhalten.clear()
    s.ansicht.view().page().runJavaScript("document.querySelector('#ansichtsknoepfe button[data-a=iso]').click()")
    assert warte(lambda: "iso" in erhalten, 5)


def test_rechte_maustaste_umschaltbar_und_hilfezeile(fenster, ws):
    _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    assert "rechts ziehen = drehen" in s.info.text().lower() and s.ansicht._rechte_taste == "drehen"
    s.b_rechts.click()
    assert s.ansicht._rechte_taste == "verschieben" and "Rechts oder Mitte ziehen = verschieben" in s.info.text()
    s.b_rechts.click()
    assert s.ansicht._rechte_taste == "drehen" and "Links oder rechts ziehen = drehen" in s.info.text()
    from PySide6.QtCore import Qt as _Qt
    v = s.ansicht.view()
    if v is not None:
        assert v.contextMenuPolicy() == _Qt.NoContextMenu                         # kein englisches Browser-Menü


# ---------------------------------------------------------------- Versionsleiste
def test_versionsleiste_klickbar_genau_dann_wenn_aktion(fenster, ws):
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    liste = dict(s.versionsleiste_klickbar())
    assert liste["Eingabe"] is False                                              # kein Eingabebild: nicht klickbar
    it = s.versionen.item(0)
    assert it.text() == "Eingabe" and "Kein Eingabebild" in it.toolTip() and not (it.flags() & Qt.ItemIsSelectable)
    assert liste["v1"] is True
    # mit Eingabebild: klickbar und zeigt es groß
    from core.dienste import import_dateien
    import_dateien.importieren(pid, b, m, png(ws / "vorlage.png", "#336699"), "ki_eingabe")
    fenster.kontext.aktualisieren()
    s._versionsliste()
    liste = dict(s.versionsleiste_klickbar())
    assert liste["Eingabe"] is True
    s.versionen.setCurrentRow(0)
    assert s._eingabe_pfad is not None and s.stapel_3d.currentWidget() is s.eingabe_ansicht
    assert "zurück" in s.eingabe_ansicht.b_zurueck.text().lower() and "v1" in s.eingabe_ansicht.b_zurueck.text()
    s._eingabe_schliessen()
    assert s._eingabe_pfad is None and s.stapel_3d.currentWidget() is s.ansicht


def test_versionswechsel_laedt_anderes_glb_und_zeigt_unterschied(fenster, ws):
    from core.dienste import projekte, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    n2, vd2 = projekte.neue_version(pid, b, m)
    glb_wuerfel(vd2 / "modell.glb")
    man = versionen.manifest_lesen(vd)
    man.update(version=n2, masse_m=[3.0, 1.0, 2.0], parameter={"aufloesung": 1024, "seed": 43})
    man["status"] = "abnahme"
    versionen.manifest_schreiben(vd2, man)
    versionen.manifest_aendern(vd, masse_m=[2.0, 1.0, 3.0], parameter={"aufloesung": 1024, "seed": 42})
    fenster.kontext.aktualisieren()
    fenster.kontext.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    geladen = []
    orig = s.ansicht.laden
    s.ansicht.laden = lambda glb, vorschau=None, kamera_behalten=False: (geladen.append((str(glb), kamera_behalten)), orig(glb, vorschau, kamera_behalten))[1]
    for i in range(s.versionen.count()):
        if s.versionen.item(i).text().startswith("v2"):
            s.versionen.setCurrentRow(i)
    assert geladen and geladen[-1][0].endswith(f"v{n2}/modell.glb") and geladen[-1][1] is True    # anderes GLB, Blickrichtung bleibt
    assert "v2 gegenüber v1" in s.vergleich.text() and "um 90° gedreht" in s.vergleich.text() and "Zufallswert 43" in s.vergleich.text()


def test_versionsvergleich_texte():
    from app.ui.versionsvergleich import unterschiede, vergleichstext
    a = {"masse_m": [2.44, 4.47, 3.90], "dreiecke": 1000, "parameter": {"aufloesung": 1024, "seed": 42}, "materialien": ["Material_0"]}
    b = {"masse_m": [3.96, 4.47, 2.40], "dreiecke": 1000, "parameter": {"aufloesung": 1024, "seed": 42}, "materialien": ["Material_0"],
         "massanpassung": {"gedreht_90": True}}
    assert unterschiede(b, a) == ["um 90° gedreht (Länge und Breite getauscht)"] or "gedreht" in unterschiede(b, a)[0]
    assert "Gleicher Zufallswert (42)" in vergleichstext(dict(a), a, 2, 1)
    c = dict(a, dreiecke=500, materialien=["Beton"])
    t = " ".join(unterschiede(c, a))
    assert "Dreiecke 500" in t and "+Beton" in t and "−Material_0" in t
    assert vergleichstext(a, None, 1, None) == "v1 ist die erste Version."


# ---------------------------------------------------------------- Rechte Spalte der 3D-Ansicht
def test_3d_spalte_nummerierte_einklappbare_abschnitte_und_material_leerzustand(fenster, ws):
    _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    assert s.s1.ist_offen() and s.s2.ist_offen() and not s.s3.ist_offen() and not s.material.ist_offen()
    assert s.s3.rumpf.isHidden()
    s.s3.setze_offen(True)
    assert not s.s3.rumpf.isHidden()
    mat = s.material
    assert mat.leer_text.isVisibleTo(s) is False                                  # zugeklappt: Text steckt im Rumpf
    mat.setze_offen(True)
    assert mat.leer_text.isVisibleTo(s) and "keine Materialien festgelegt" in mat.leer_text.text()
    assert not mat.b_zuordnen.isVisibleTo(s) and not mat.schritt_leiste.isVisibleTo(s)
    assert [c.text() for c in mat._schritt_chips] == ["1  Ansehen", "2  Korrigieren", "3  Ergebnis"]


# ---------------------------------------------------------------- Entscheiden direkt in der Ansicht
def _zwei_versionen(fenster, ws):
    from core.dienste import projekte, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    n2, vd2 = projekte.neue_version(pid, b, m)
    glb_wuerfel(vd2 / "modell.glb")
    man = versionen.manifest_lesen(vd)
    man.update(version=n2)
    versionen.manifest_schreiben(vd2, man)
    return pid, b, m, (n, vd), (n2, vd2)


def test_entscheiden_direkt_nehmen_mit_versionswahl_und_weiter_zum_naechsten(fenster, ws, monkeypatch):
    from app.ui import entscheidung
    from core.dienste import versionen
    pid, b, m, (n, vd), (n2, vd2) = _zwei_versionen(fenster, ws)
    m2, k2, vdm2 = _zweites_modell(ws, pid, b)
    monkeypatch.setattr(entscheidung, "frage", lambda *a, **k: True)
    fenster.kontext.aktualisieren()
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    e.beginnen()
    assert fenster.aktuelle_ansicht() == "abnahme" and e._gewaehlt is not None                   # kein Pflichtsprung nach 3D
    erstes = e._gewaehlt[1]
    if erstes != m:
        e.waehle(b, m)
    assert set(e.vorschau.versions_knoepfe) >= {1, 2} and "Modell" in e.vorschau.unter.text()
    assert "v2 gegenüber v1" in e.vorschau.vergleich.text() or "gleiche" in e.vorschau.vergleich.text()
    e._version_zeigen(1)                                                                           # v1 ansehen und diese nehmen
    assert e._gezeigt == 1
    e._nehmen()
    assert versionen.manifest_lesen(vd)["status"] == "abgenommen" and versionen.manifest_lesen(vd2)["status"] == "abnahme"
    assert e._gewaehlt is not None and e._gewaehlt[1] == m2                                        # automatisch das nächste offene Modell


def test_anmerkungen_ohne_nachbessern_sichtbar_und_werden_mitgegeben(fenster, ws, monkeypatch):
    from app.ui import entscheidung
    from core.dienste import projekte, versionen
    pid, b, m, (n, vd), (n2, vd2) = _zwei_versionen(fenster, ws)
    versionen.manifest_aendern(vd2, anmerkung="Zinnen nicht rosa")
    versionen.markierung_hinzu(vd, "Dach zu flach", [0, 1, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    md = projekte.modell_pfad(pid, b, m)
    offen = entscheidung.offene_anmerkungen(md)
    assert (2, "Zinnen nicht rosa") in offen and any("Dach zu flach" in t for _, t in offen)
    assert entscheidung.anmerkungs_chip(2) == "2 Anmerkungen offen" and entscheidung.anmerkungs_chip(1) == "1 Anmerkung offen"
    fenster.kontext.aktualisieren()
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    assert e._kacheln[0].anmerkungen is not None and "2 Anmerkungen offen" in e._kacheln[0].anmerkungen.text()
    e.waehle(b, m)
    assert "2 Anmerkungen offen" in e.vorschau.wuensche.text() and "Zinnen nicht rosa" in e.vorschau.wuensche.text()
    assert "2 Anmerkungen werden mitgegeben" in e.vorschau.b_nachbessern.property("hk_text")
    text = e.anmerkungen_text(e._finde(b, m))
    assert "Zinnen nicht rosa" in text and "Dach zu flach" in text
    # Projektbaum zeigt es ebenfalls (Tooltip am Modelleintrag)
    from PySide6.QtWidgets import QTreeWidgetItemIterator
    it, gefunden = QTreeWidgetItemIterator(fenster.baum.baum), False
    while it.value():
        gefunden = gefunden or "2 Anmerkungen offen" in it.value().toolTip(0)
        it += 1
    assert gefunden
    # Nachbessern ohne Anmerkung fragt nach
    for x in (vd, vd2):
        versionen.manifest_aendern(x, anmerkung="")
    versionen.markierung_erledigt(vd, 1, True)
    fragen = []
    monkeypatch.setattr(e, "_frage_text", lambda: fragen.append(1) or "")
    e._nachbessern()
    assert fragen == [1]


# ---------------------------------------------------------------- Nachbessern: Seed und Dreiecksbudget
def test_neu_kneten_neuer_seed_und_budget_aus_auftrag(fenster, ws):
    from app.ui import entscheidung
    from core.dienste import auftraege, projekte, versionen
    pid, b, m, (n, vd), (n2, vd2) = _zwei_versionen(fenster, ws)
    for x, sd in ((vd, 42), (vd2, 44)):
        versionen.manifest_aendern(x, parameter={"aufloesung": 1024, "seed": sd})
    md = projekte.modell_pfad(pid, b, m)
    assert entscheidung.neuer_seed(md) == 45
    auftraege.anlegen(pid, {"titel": "Axt", "bereich": b, "modell": m, "weg": "ki", "max_dreiecke": 1000})
    png(md / "quellen").parent.mkdir(exist_ok=True)
    (md / "quellen").mkdir(exist_ok=True)
    png(md / "quellen" / "ref.png")
    fenster.kontext.aktualisieren()
    ws_ = fenster.kontext.warteschlange
    gesehen = []
    echt = ws_.einreihen
    ws_.einreihen = lambda art, daten: (gesehen.append(dict(daten)), "x-%d" % len(gesehen))[1]
    meldungen = []
    k = entscheidung.zu_ziel(fenster.kontext, b, m, n2)
    assert entscheidung.neu_kneten(k, lambda t, ok=True: meldungen.append(t), "Zinnen grau")
    assert gesehen[0]["seed"] == 45 and gesehen[0]["max_dreiecke"] == 1000 and "45" in meldungen[0]
    versionen.manifest_aendern(vd2, parameter={"aufloesung": 1024, "seed": 45})        # (die neue Version hätte Seed 45)
    assert entscheidung.neuer_seed(md) == 46                                              # zweites Nachbessern: wieder ein neuer Wert
    # Reihenfolge Modell-Einstellung -> Auftrag -> Bereichsbudget (ohne Wert in der Basisversion)
    for a in auftraege.liste(pid):
        auftraege.status_setzen(pid, a["id"], "verworfen")
    projekte.modell_speichern(pid, b, m, {"einstellungen": {"max_dreiecke": 20000}})
    assert entscheidung.dreiecks_ziel(entscheidung.zu_ziel(fenster.kontext, b, m, n2)) == 20000
