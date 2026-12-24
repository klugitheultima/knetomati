"""UI5: Aufträge in der Werkstatt öffnen, Modelle ohne Version/Quelle, Anhänge ansehen und übernehmen (nur neutrale Demodaten)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PySide6.QtCore import Qt

from tests.test_gui import _doppelklick, fenster, glb_wuerfel, modell_mit_version, png, warte, ws  # noqa: F401


def _hash(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _demo_auftrag(ws, weg="skript", mit_modell=True, bereich_name="Zubehoer"):
    """Demo-Projekt mit neuem Bereich, leerem Modell (keine Version, keine Quelle) und Auftrag mit vier Anhängen."""
    from core.dienste import auftraege, projekte
    p = projekte.anlegen("Demoprojekt", "dateien")["id"]
    b = projekte.bereich_anlegen(p, bereich_name)
    m = projekte.modell_anlegen(p, b, "Demoschild") if mit_modell else "demoschild"
    a = auftraege.anlegen(p, {"titel": "Demo-Schild", "bereich": b, "modell": m, "weg": weg, "absender": "Demo-KI",
                              "beschreibung": "Ein flacher Demoschild mit Griff.\n- Schildfläche nach −Z.",
                              "masse": [{"was": "hoehe", "wert": 1.1, "einheit": "m"}], "max_dreiecke": 1800,
                              "anhaenge": ["vorlage.png", "bestand.glb", "notiz.md", "daten.json"]})
    ad = auftraege.ordner(p, a["id"]) / "anhaenge"
    png(ad / "vorlage.png", "#3366aa")
    glb_wuerfel(ad / "bestand.glb")
    (ad / "notiz.md").write_text("# Demo-Notiz\n\nNur **lesen**.\n", encoding="utf-8")
    (ad / "daten.json").write_text('{"a": 1, "b": [1, 2]}', encoding="utf-8")
    return p, b, m, a["id"], ad


def _oeffne_auftraege(fenster, p):
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    fenster.zeige("auftraege")
    return fenster.seiten["auftraege"]


# ---------------------------------------------------------------- Kern
def test_anhaenge_liste_und_auftrag_zum_modell(ws):
    from core.dienste import auftraege
    p, b, m, aid, ad = _demo_auftrag(ws)
    (ad / "extra.txt").write_text("x", encoding="utf-8")
    an = auftraege.anhaenge(p, aid)
    assert [x["datei"] for x in an] == ["vorlage.png", "bestand.glb", "notiz.md", "daten.json", "extra.txt"]
    assert [x["art"] for x in an] == ["bild", "3d", "text", "text", "text"]
    assert auftraege.zum_modell(p, b, m)["id"] == aid
    auftraege.status_setzen(p, aid, "verworfen")
    assert auftraege.zum_modell(p, b, m) is None                         # verworfene zählen nicht


# ---------------------------------------------------------------- Doppelklick / Menü in der Auftragsliste
def test_doppelklick_oeffnet_auftrag_in_der_werkstatt(fenster, ws):
    p, b, m, aid, ad = _demo_auftrag(ws)
    av = _oeffne_auftraege(fenster, p)
    assert warte(lambda: aid in av._karten, 3)
    _doppelklick(av._karten[aid])
    assert warte(lambda: fenster.aktuelle_ansicht() == "werkstatt", 3)
    k = fenster.kontext
    assert (k.bereich, k.modell) == (b, m)
    wb = fenster.seiten["werkstatt"].werkbank
    assert fenster.seiten["werkstatt"].currentWidget() is wb
    assert wb.auftrag_karte.isVisibleTo(wb) and wb.a_titel.text() == "Demo-Schild"
    assert "Höhe 1,1 m" in wb.a_werte["masse"].text() and "1.800" in wb.a_werte["budget"].text()
    assert "Demoschild mit Griff" in wb.a_beschr.toPlainText()
    assert wb.anh.count() == 4 and wb.anh.isVisibleTo(wb)               # Anhänge als Kacheln
    # UI6: das einzige Bild steht gleich als Vorschau im Editor (noch nicht übernommen), die Galerie ist einen Klick entfernt
    assert wb.mitte_stapel.currentIndex() == 0 and wb._vorschau == ad / "vorlage.png" and wb.canvas.hat_bild()
    assert wb.vorschau_leiste.isVisibleTo(wb) and len(wb.galerie.kacheln) == 4
    assert [a.text() for a in wb.b_leer_ref.menu().actions()] == ["🖼  vorlage.png"]
    assert wb.b_leer_glb.isEnabled() and wb.b_leer_frei.isEnabled()
    assert "bauen lassen" in wb.b_leer_frei.text()                       # Weg „Skript“


def test_menue_und_knopf_in_der_werkstatt_oeffnen(fenster, ws):
    p, b, m, aid, ad = _demo_auftrag(ws)
    av = _oeffne_auftraege(fenster, p)
    av.gewaehlt = aid
    av.neu()
    texte = [a.text() for a in av.menue_fuer(av._auftrag(aid)).actions() if a.text()]
    assert "🖐 In der Werkstatt öffnen" in texte
    assert av.d_werkstatt.isEnabled()
    assert av.d_anh.count() == 4                                         # Anhänge auch im Detail der Tafel
    av.d_werkstatt.click()
    assert warte(lambda: fenster.aktuelle_ansicht() == "werkstatt", 3)
    assert fenster.kontext.modell == m


def test_doppelklick_mit_version_oeffnet_weiter_das_ergebnis(fenster, ws):
    from core.dienste import auftraege
    pid, b, m, n, vd = modell_mit_version(ws)
    a = auftraege.anlegen(pid, {"titel": "Demo", "bereich": b, "modell": m})
    av = _oeffne_auftraege(fenster, pid)
    assert warte(lambda: a["id"] in av._karten, 3)
    _doppelklick(av._karten[a["id"]])
    assert warte(lambda: fenster.aktuelle_ansicht() == "ansicht", 3)


def test_fehlendes_modell_wird_beim_oeffnen_leer_angelegt(fenster, ws):
    from core.dienste import projekte
    p, b, m, aid, ad = _demo_auftrag(ws, mit_modell=False)
    av = _oeffne_auftraege(fenster, p)
    assert av.in_werkstatt_oeffnen(av._auftrag(aid))
    assert warte(lambda: fenster.aktuelle_ansicht() == "werkstatt", 3)
    assert (projekte.modell_pfad(p, b, m) / "modell.json").is_file() and fenster.kontext.modell == m


# ---------------------------------------------------------------- Werkstatt mit leerem Modell
def test_leeres_modell_im_neuen_bereich_per_baum_anklickbar(fenster, ws):
    """Auch ein von außen angelegtes Modell (nur modell.json, ohne quellen/ und versionen/) ist wählbar und zeigt den Leerzustand."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QTreeWidgetItemIterator
    p, b, m, aid, ad = _demo_auftrag(ws)
    from core.dienste import projekte
    bd = projekte.projekt_pfad(p) / "bereiche" / "neu_von_aussen"
    (bd / "nackt").mkdir(parents=True)
    (bd / "bereich.json").write_text('{"id": "neu_von_aussen", "name": "neu_von_aussen"}', encoding="utf-8")
    (bd / "nackt" / "modell.json").write_text('{"id": "nackt", "name": "nackt", "status": "neu"}', encoding="utf-8")
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    fenster.zeige("werkstatt")
    baum = fenster.baum.baum
    wb = fenster.seiten["werkstatt"].werkbank
    for ziel_b, ziel_m, mit_auftrag in ((b, m, True), ("neu_von_aussen", "nackt", False)):
        it = QTreeWidgetItemIterator(baum)
        gefunden = None
        while it.value():
            d = it.value().data(0, Qt.UserRole)
            if d and d[0] == "modell" and d[1:3] == (ziel_b, ziel_m):
                gefunden = it.value()
            it += 1
        assert gefunden is not None
        QTest.mouseClick(baum.viewport(), Qt.LeftButton, Qt.NoModifier, baum.visualItemRect(gefunden).center())
        assert warte(lambda: k.modell == ziel_m, 3)
        assert fenster.seiten["werkstatt"].currentWidget() is wb
        assert ziel_m in wb.a_ort.text().lower()                         # sichtbar, welches Modell offen ist
        assert (wb._auftrag is not None) == mit_auftrag
        if mit_auftrag:                                                  # UI6: einziges Anhangbild als Vorschau im Editor
            assert wb.mitte_stapel.currentIndex() == 0 and wb.vorschau_leiste.isVisibleTo(wb)
        else:
            assert wb.mitte_stapel.currentIndex() == 1 and wb.leer_titel.text() == "Fang mit einem Bild an"   # UI7: kein „Noch keine Version“
            assert wb.leer_ablage.isVisibleTo(wb) and not wb.vorschau_leiste.isVisibleTo(wb)


def test_referenzbild_uebernehmen_kopiert_und_wird_eingabe(fenster, ws):
    from core.dienste import projekte
    p, b, m, aid, ad = _demo_auftrag(ws)
    vorher = {f.name: _hash(f) for f in ad.iterdir()}
    av = _oeffne_auftraege(fenster, p)
    av.in_werkstatt_oeffnen(av._auftrag(aid))
    wb = fenster.seiten["werkstatt"].werkbank
    assert warte(lambda: wb._vorschau is not None, 3)
    md = projekte.modell_pfad(p, b, m)
    assert not (md / "quellen" / "vorlage.png").exists()                 # nur ansehen kopiert nichts
    wb.b_leer_ref.menu().actions()[0].trigger()
    assert (md / "quellen" / "vorlage.png").is_file()
    assert warte(lambda: wb.canvas.hat_bild(), 3) and wb.mitte_stapel.currentIndex() == 0
    assert json.loads((md / "modell.json").read_text(encoding="utf-8"))["eingabe"] == "vorlage.png"
    q = json.loads((md / "quellen" / "quellen.json").read_text(encoding="utf-8"))
    assert q[0]["herkunft"] == "auftrag" and q[0]["lizenz"] == "von Projekt geliefert" and q[0]["original"] == str(ad / "vorlage.png")
    wb.anhang_uebernehmen(ad / "vorlage.png")                           # zweimal: keine zweite Kopie
    assert len(json.loads((md / "quellen" / "quellen.json").read_text(encoding="utf-8"))) == 1
    assert {f.name: _hash(f) for f in ad.iterdir()} == vorher           # Anhänge unverändert


def test_bestands_glb_als_vergleich_uebernehmen(fenster, ws):
    from core.dienste import projekte
    p, b, m, aid, ad = _demo_auftrag(ws)
    av = _oeffne_auftraege(fenster, p)
    av.in_werkstatt_oeffnen(av._auftrag(aid))
    wb = fenster.seiten["werkstatt"].werkbank
    wb.b_leer_glb_nehmen.menu().actions()[0].trigger()
    md = projekte.modell_pfad(p, b, m)
    q = json.loads((md / "quellen" / "quellen.json").read_text(encoding="utf-8"))
    assert q[0]["datei"] == "bestand.glb" and q[0]["art"] == "fremd_asset"
    assert warte(lambda: wb.liste.count() == 1, 3)
    assert wb._vorschau == ad / "vorlage.png" and not (md / "quellen" / "vorlage.png").exists()   # Bild bleibt nur Vorschau


def test_freigeben_aus_der_werkstatt(fenster, ws):
    from core.dienste import auftraege
    p, b, m, aid, ad = _demo_auftrag(ws)
    av = _oeffne_auftraege(fenster, p)
    av.in_werkstatt_oeffnen(av._auftrag(aid))
    wb = fenster.seiten["werkstatt"].werkbank
    wb.b_leer_frei.click()
    assert auftraege.lade(p, aid)["status"] == "freigegeben"
    assert warte(lambda: not wb.b_leer_frei.isEnabled(), 3) and not wb.b_a_frei.isEnabled()


# ---------------------------------------------------------------- Anhänge ansehen
def test_anhaenge_ansehen_bild_text_json_glb_nur_lesen(fenster, ws):
    p, b, m, aid, ad = _demo_auftrag(ws)
    vorher = {f.name: _hash(f) for f in ad.iterdir()}
    av = _oeffne_auftraege(fenster, p)
    av.in_werkstatt_oeffnen(av._auftrag(aid))
    wb = fenster.seiten["werkstatt"].werkbank
    d = wb.anhang_ansehen(str(ad / "vorlage.png"))
    assert d.art == "bild" and not d.bild.pixmap().isNull()
    d.accept()
    d = wb.anhang_ansehen(str(ad / "notiz.md"))
    assert d.art == "text" and "Demo-Notiz" in d.text.toPlainText() and d.text.isReadOnly()
    d.accept()
    d = wb.anhang_ansehen(str(ad / "daten.json"))
    assert '"b": [' in d.text.toPlainText() and d.text.isReadOnly()     # hübsch eingerückt
    d.accept()
    d = wb.anhang_ansehen(str(ad / "bestand.glb"))
    assert d.art == "3d" and d.viewer is not None and d.viewer._glb == ad / "bestand.glb"
    d.accept()
    warte(sek=0.2)
    it = wb.anh.item(0)
    texte = [a.text() for a in wb.anh.menue_fuer(it).actions()]
    assert texte == ["🖼  Bild ansehen", "⬇  Als Eingabe übernehmen"]
    assert {f.name: _hash(f) for f in ad.iterdir()} == vorher


def test_auftragstafel_detail_bleibt_lesbar(fenster, ws):
    """Viele Karten drücken das Detail nicht mehr zusammen: Tafel und Detail teilen sich die Höhe."""
    from core.dienste import auftraege
    p, b, m, aid, ad = _demo_auftrag(ws)
    for i in range(12):
        auftraege.anlegen(p, {"titel": f"Demo {i} mit einem recht langen Titel zum Umbrechen", "absender": "ein sehr langer Absendername"})
    av = _oeffne_auftraege(fenster, p)
    warte(sek=0.4)
    assert av.detail_scroll.height() >= 240
    for c in av._karten.values():
        assert c.minimumSizeHint().width() <= c.width() + 1               # langer Absender verbreitert die Karte nicht
