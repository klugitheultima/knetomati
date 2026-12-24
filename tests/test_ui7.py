"""UI7: Bildleiste über dem Editor, Wechsel per Klick/Pfeiltaste, Ziehen in Eingaben/Editor, Hauptbild fürs Kneten,
Ansichten, klare nächste Schritte statt „Noch keine Version“.

Nur neutrale Demodaten."""

from __future__ import annotations

import json
from pathlib import Path

import warnings

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication

from tests.test_gui import fenster, glb_wuerfel, png, warte, ws  # noqa: F401
from tests.test_ui6 import _demo, _hash, _werkbank


def _mj(p, b, m) -> dict:
    from core.dienste import projekte
    return projekte.modell_lade(p, b, m)


def _quellen(p, b, m) -> list[dict]:
    from core.dienste import projekte
    f = projekte.modell_pfad(p, b, m) / "quellen" / "quellen.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []


def _loslassen(widget, pfade):
    """Wie Loslassen nach dem Ziehen: Datei-Links (wie aus dem Dateimanager oder der Anhangsliste)."""
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(p)) for p in pfade])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        rein = QDragEnterEvent(QPoint(10, 10), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(widget, rein)                                 # erst „darüber“, dann loslassen – wie echt
    assert rein.isAccepted()
    QApplication.sendEvent(widget, QDropEvent(QPointF(10, 10), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier))
    warte(sek=0.2)


def _drei(ws, **kw):
    return _demo(ws, bilder=("ansicht_vorn.png", "ansicht_seite.png", "ansicht_hinten.png"), **kw)


# ---------------------------------------------------------------- Kern
def test_ansicht_setzen_und_modell_lesen(ws):
    import pytest
    from core.dienste import import_dateien, projekte, vorbereitung
    p = projekte.anlegen("Demoprojekt", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Zubehoer")
    m = projekte.modell_anlegen(p, b, "Demokiste")
    for n, f in (("vorn.png", "#3366aa"), ("seite.png", "#aa6633")):
        import_dateien.importieren(p, b, m, png(ws / n, f), "ki_eingabe")
    projekte.modell_speichern(p, b, m, {"eingabe": "vorn.png"})
    import_dateien.ansicht_setzen(p, b, m, "seite.png", "seite")
    import_dateien.ansicht_setzen(p, b, m, "vorn.png", "vorn")
    import_dateien.ansicht_setzen(p, b, m, "vorn.png", "")                       # leer = Angabe weg
    with pytest.raises(ValueError):
        import_dateien.ansicht_setzen(p, b, m, "vorn.png", "schraeg")
    with pytest.raises(FileNotFoundError):
        import_dateien.ansicht_setzen(p, b, m, "fehlt.png", "vorn")
    r = vorbereitung.modell_lesen(p, b, m)
    an = {a["datei"]: a for a in r["ansichten"]}
    assert an["seite.png"]["ansicht"] == "seite" and not an["seite.png"]["hauptbild"]
    assert an["vorn.png"]["ansicht"] == "" and an["vorn.png"]["hauptbild"]
    assert r["eingabe"].endswith("vorn.png")


def test_kneten_kennt_nur_ein_bild_pro_lauf():
    """TRELLIS.2 (ComfyUI-Knoten) bekommt genau ein Bild: Mehrere Ansichten werden NICHT gemeinsam geknetet."""
    from core.motoren.comfyui import baue_graph
    g = baue_graph("eingabe.png")
    laden = [n for n in g.values() if n["class_type"] == "LoadImage"]
    assert len(laden) == 1 and laden[0]["inputs"]["image"] == "eingabe.png"


# ---------------------------------------------------------------- Bildleiste, Wechsel, Pfeiltasten
def test_bildleiste_zeigt_alle_bilder_und_wechselt_sofort(fenster, ws):
    p, b, m, aid, ad = _drei(ws)
    vorher = {f.name: _hash(f) for f in ad.iterdir()}
    wb = _werkbank(fenster, p, aid)
    bl = wb.bildleiste
    assert bl.isVisibleTo(wb) and [Path(x).name for x in bl.pfade()] == ["ansicht_vorn.png", "ansicht_seite.png", "ansicht_hinten.png"]
    assert wb.mitte_stapel.currentIndex() == 0 and wb.im_editor() == ad / "ansicht_vorn.png"      # gleich etwas zu sehen
    assert bl.daumen[str(ad / "ansicht_vorn.png")].property("gewaehlt") == "true"
    assert "Bild 1 von 3" in wb.vorschau_text.text()
    # Klick auf ein anderes Bild in der Leiste: sofort im Editor, nichts kopiert
    bl.daumen[str(ad / "ansicht_seite.png")].geklickt.emit(str(ad / "ansicht_seite.png"))
    assert wb.im_editor() == ad / "ansicht_seite.png" and "ansicht_seite.png" in wb.vorschau_text.text()
    assert bl.daumen[str(ad / "ansicht_seite.png")].property("gewaehlt") == "true"
    assert bl.daumen[str(ad / "ansicht_vorn.png")].property("gewaehlt") == "false"
    assert wb.anh.currentItem().data(Qt.UserRole) == str(ad / "ansicht_seite.png")             # auch links markiert
    # Pfeiltasten (über die Leiste): weiter und rundherum zurück
    assert bl.blaettern(1) == str(ad / "ansicht_hinten.png") and wb.im_editor() == ad / "ansicht_hinten.png"
    assert bl.blaettern(1) == str(ad / "ansicht_vorn.png")
    assert bl.blaettern(-1) == str(ad / "ansicht_hinten.png")
    # Klick in der Anhangsliste links wechselt ebenso
    wb.anh.gewaehlt.emit(str(ad / "ansicht_vorn.png"))
    assert wb.im_editor() == ad / "ansicht_vorn.png"
    from core.dienste import projekte
    assert not list((projekte.modell_pfad(p, b, m) / "quellen").glob("*.png"))
    assert {f.name: _hash(f) for f in ad.iterdir()} == vorher


def test_pfeiltaste_am_editor(fenster, ws):
    from PySide6.QtTest import QTest
    p, b, m, aid, ad = _drei(ws)
    wb = _werkbank(fenster, p, aid)
    wb.canvas.setFocus()
    warte(sek=0.1)
    QTest.keyClick(wb.canvas, Qt.Key_Right)
    assert warte(lambda: wb.im_editor() == ad / "ansicht_seite.png", 2)
    QTest.keyClick(wb.canvas, Qt.Key_Left)
    assert warte(lambda: wb.im_editor() == ad / "ansicht_vorn.png", 2)


def test_galerie_kachel_klick_zeigt_bild_im_editor(fenster, ws):
    p, b, m, aid, ad = _drei(ws)
    wb = _werkbank(fenster, p, aid)
    wb.zeige_galerie(True)
    assert wb.mitte_stapel.currentIndex() == 1
    assert wb.galerie.kacheln[str(ad / "ansicht_vorn.png")].im_editor.isVisibleTo(wb)          # „● im Editor“
    wb.galerie.kacheln[str(ad / "ansicht_hinten.png")].bild.geklickt.emit()                    # Klick auf die Vorschau
    assert wb.mitte_stapel.currentIndex() == 0 and wb.im_editor() == ad / "ansicht_hinten.png"   # Galerie weg, Bild da
    wb.zeige_galerie(True)                                                                      # zurückholen
    assert wb.galerie.kacheln[str(ad / "ansicht_hinten.png")].im_editor.isVisibleTo(wb)
    assert not wb.galerie.kacheln[str(ad / "ansicht_vorn.png")].im_editor.isVisibleTo(wb)
    g = wb.galerie.kacheln[str(ad / "bestand.glb")]
    g.bild.geklickt.emit()                                                                      # 3D: Ansehen-Fenster
    assert wb._anh_dialog is not None and wb._anh_dialog.art == "3d"
    wb._anh_dialog.accept()
    warte(sek=0.2)


def test_klick_in_eingaben_wechselt_und_zeigt_hauptbild(fenster, ws):
    p, b, m, aid, ad = _drei(ws, weg="ki")                     # UI10: beim Weg „Skript“ gibt es kein „geknetet wird …“ mehr
    wb = _werkbank(fenster, p, aid)
    md = wb.kontext.modell_dir()
    wb.anhang_arbeiten(str(ad / "ansicht_vorn.png"))
    wb.anhang_arbeiten(str(ad / "ansicht_seite.png"))
    assert _mj(p, b, m)["eingabe"] == "ansicht_vorn.png"                                       # erstes bleibt Hauptbild
    assert wb.im_editor() == md / "quellen" / "ansicht_seite.png"
    assert wb.bereit_leiste.isVisibleTo(wb) and "geknetet wird ★ ansicht_vorn.png" in wb.bereit_text.text()
    assert wb.b_haupt.isVisibleTo(wb) and "★ <b>ansicht_vorn.png</b>" in wb.kneten_info.text()
    # Eingaben-Liste: Klick (Zeile wählen) holt das andere Bild
    reihe = [wb.liste.item(i).data(Qt.UserRole) for i in range(wb.liste.count())].index(str(md / "quellen" / "ansicht_vorn.png"))
    wb.liste.setCurrentRow(reihe)
    assert wb.im_editor() == md / "quellen" / "ansicht_vorn.png" and not wb.b_haupt.isVisibleTo(wb)
    assert wb.bildleiste.daumen[str(md / "quellen" / "ansicht_vorn.png")].e["haupt"]
    # noch nicht übernommenes Bild steht als Anhang in der Leiste, übernommene als Eingabe
    arten = {Path(e["pfad"]).name: e["art"] for e in wb.bildleiste.eintraege}
    assert arten == {"ansicht_seite.png": "quelle", "ansicht_vorn.png": "quelle", "ansicht_hinten.png": "anhang"}


def test_hauptbild_wechseln_und_kneten_nimmt_hauptbild(fenster, ws):
    p, b, m, aid, ad = _drei(ws, weg="ki")
    wb = _werkbank(fenster, p, aid)
    md = wb.kontext.modell_dir()
    wb.anhang_arbeiten(str(ad / "ansicht_vorn.png"))
    wb.anhang_arbeiten(str(ad / "ansicht_seite.png"))
    wb.b_haupt.click()                                                                          # ★ Fürs Kneten nehmen
    assert _mj(p, b, m)["eingabe"] == "ansicht_seite.png"
    assert warte(lambda: not wb.b_haupt.isVisibleTo(wb), 2)
    # Hauptbild aus einem noch nicht übernommenen Anhang: wird dabei übernommen
    wb.setze_hauptbild(str(ad / "ansicht_hinten.png"))
    assert (md / "quellen" / "ansicht_hinten.png").is_file() and _mj(p, b, m)["eingabe"] == "ansicht_hinten.png"
    # Kneten mit einer anderen Ansicht im Editor: geknetet (und gezeigt) wird das Hauptbild
    wb.zeige_bild(md / "quellen" / "ansicht_vorn.png")
    wb._kneten()
    jobs = wb.kontext.warteschlange.liste()
    assert jobs and Path(jobs[-1]["daten"]["bild"]).name == "ansicht_hinten.png"
    assert wb.im_editor() == md / "quellen" / "ansicht_hinten.png"
    assert warte(lambda: all(j["status"] == "fertig" for j in wb.kontext.warteschlange.liste()), 5)   # Attrappe fertig laufen lassen


def test_ansicht_aus_der_werkstatt(fenster, ws):
    p, b, m, aid, ad = _drei(ws)
    wb = _werkbank(fenster, p, aid)
    md = wb.kontext.modell_dir()
    wb.anhang_arbeiten(str(ad / "ansicht_vorn.png"))
    wb.anhang_arbeiten(str(ad / "ansicht_seite.png"))
    texte = [a.text().strip() for a in wb.b_ansicht.menu().actions()]
    assert "Seitlich" in " ".join(texte)
    next(a for a in wb.b_ansicht.menu().actions() if "Seitlich" in a.text()).trigger()
    assert [q.get("ansicht") for q in _quellen(p, b, m) if q["datei"] == "ansicht_seite.png"] == ["seite"]
    assert warte(lambda: "Seitlich" in wb.b_ansicht.text(), 2)
    assert wb.bildleiste.daumen[str(md / "quellen" / "ansicht_seite.png")].marke.text() == "Seitlich"
    assert any("(Seitlich)" in wb.liste.item(i).text() for i in range(wb.liste.count()))
    # Menü der Bildleiste bietet Hauptbild und Ansicht
    texte = [a.text() for a in wb.bildleiste.menue_fuer(str(md / "quellen" / "ansicht_seite.png")).actions()]
    assert any("Hauptbild" in t for t in texte) and any("Ansicht: Seitlich" in t for t in texte)
    # bearbeitete Fassung erbt die Ansicht
    wb.canvas.bild_geaendert = True
    neu = wb._speichern()
    assert [q.get("ansicht") for q in _quellen(p, b, m) if q["datei"] == neu.name] == ["seite"]
    assert _mj(p, b, m)["eingabe"] == "ansicht_vorn.png"                                       # Hauptbild bleibt


# ---------------------------------------------------------------- Ziehen
def test_anhang_in_eingaben_ziehen_uebernimmt(fenster, ws):
    p, b, m, aid, ad = _drei(ws)
    vorher = {f.name: _hash(f) for f in ad.iterdir()}
    wb = _werkbank(fenster, p, aid)
    md = wb.kontext.modell_dir()
    # Die Anhangsliste liefert beim Ziehen Datei-Links
    mime = wb.anh.mimeData([wb.anh.item(0)])
    assert [u.toLocalFile() for u in mime.urls()] == [str(ad / "ansicht_vorn.png")]
    _loslassen(wb.ablage, [ad / "ansicht_vorn.png", ad / "ansicht_seite.png"])                  # zwei auf einmal
    assert (md / "quellen" / "ansicht_vorn.png").is_file() and (md / "quellen" / "ansicht_seite.png").is_file()
    assert _mj(p, b, m)["eingabe"] == "ansicht_vorn.png"                                       # erstes = Hauptbild
    assert wb.im_editor() == md / "quellen" / "ansicht_seite.png"                              # zuletzt abgelegtes im Editor
    assert {q["herkunft"] for q in _quellen(p, b, m)} == {"auftrag"}
    # in die Liste „Eingaben“ selbst
    _loslassen(wb.liste.viewport(), [ad / "ansicht_hinten.png"])
    assert warte(lambda: (md / "quellen" / "ansicht_hinten.png").is_file(), 2)
    assert wb.im_editor() == md / "quellen" / "ansicht_hinten.png"
    # nochmal: keine zweite Kopie
    _loslassen(wb.ablage, [ad / "ansicht_hinten.png"])
    assert len(_quellen(p, b, m)) == 3
    assert {f.name: _hash(f) for f in ad.iterdir()} == vorher


def test_anhang_auf_den_editor_und_die_bildleiste_ziehen(fenster, ws):
    p, b, m, aid, ad = _drei(ws)
    wb = _werkbank(fenster, p, aid)
    md = wb.kontext.modell_dir()
    _loslassen(wb.canvas, [ad / "ansicht_seite.png"])
    assert warte(lambda: (md / "quellen" / "ansicht_seite.png").is_file(), 2)
    assert warte(lambda: wb.im_editor() == md / "quellen" / "ansicht_seite.png", 2)
    _loslassen(wb.bildleiste, [ad / "ansicht_hinten.png"])
    assert (md / "quellen" / "ansicht_hinten.png").is_file() and wb.im_editor() == md / "quellen" / "ansicht_hinten.png"


def test_eigenes_bild_aus_dem_dateimanager_geht_ueber_den_import(fenster, ws, monkeypatch):
    from core.dienste import import_dateien
    p, b, m, aid, ad = _drei(ws)
    wb = _werkbank(fenster, p, aid)
    md = wb.kontext.modell_dir()
    gerufen = []

    def import_ohne_dialog(pfade, bereich="", modell=""):                 # statt des Import-Dialogs (Lizenzabfrage)
        gerufen.append(list(pfade))
        for x in pfade:
            import_dateien.importieren(p, bereich, modell, x, "ki_eingabe")
    monkeypatch.setattr(wb.fenster, "importieren", import_ohne_dialog)
    eigen = png(ws / "eigene_skizze.png", "#22aa22")
    _loslassen(wb.liste.viewport(), [eigen])
    assert gerufen == [[str(eigen)]]
    assert warte(lambda: wb.im_editor() == md / "quellen" / "eigene_skizze.png", 2)


# ---------------------------------------------------------------- klare Zustände statt „Noch keine Version“
def test_bild_bereit_statt_noch_keine_version(fenster, ws):
    p, b, m, aid, ad = _demo(ws, bilder=("foto.png",), glb=False, weg="ki")
    wb = _werkbank(fenster, p, aid)
    wb.vorschau_uebernehmen()
    assert wb.bereit_leiste.isVisibleTo(wb)
    assert "Bild bereit – jetzt kneten oder an die KI geben" in wb.bereit_text.text()
    assert wb.b_bereit_kneten.isVisibleTo(wb) and "Freigeben" in wb.b_bereit_ki.text()       # offener Auftrag: freigeben
    assert "noch nicht gebaut" in wb.a_ort.text() and "keine Version" not in wb.a_ort.text()
    for w in (wb.leer_titel, wb.bereit_text, wb.vorschau_text, wb.a_ort, wb.kneten_info):
        assert "Noch keine Version" not in w.text()
    wb.b_bereit_ki.click()
    from core.dienste import auftraege
    assert auftraege.lade(p, aid)["status"] == "freigegeben"


def test_skript_mit_laufender_ki_arbeit(fenster, ws):
    from core import pfade
    from core.dienste import auftraege
    p, b, m, aid, ad = _demo(ws, bilder=("foto.png",), glb=False, weg="skript")
    wb = _werkbank(fenster, p, aid)
    wb.vorschau_uebernehmen()
    # UI10: Skript-Auftrag – oben steht, was zu tun ist („Von KI bauen lassen“), keine grüne „Jetzt kneten“-Leiste
    assert wb.skript_leiste.isVisibleTo(wb) and not wb.ki_hinweis.isVisibleTo(wb) and not wb.bereit_leiste.isVisibleTo(wb)
    auftraege.bearbeitung_setzen(p, aid, "Demo-Sitzung", bis=60)
    wb.kontext.aktualisieren()
    assert warte(lambda: wb.ki_hinweis.isVisibleTo(wb), 2)
    assert "Wird gerade gebaut – du musst nichts tun." in wb.ki_text.text()
    assert not wb.bereit_leiste.isVisibleTo(wb)                                                 # keine zweite Aufforderung
    assert not wb.skript_leiste.isVisibleTo(wb)
    auftraege.bearbeitung_beenden(p, aid)
    wach = pfade.werkstatt() / "wach"
    wach.mkdir(parents=True, exist_ok=True)
    (wach / "demo.json").write_text(json.dumps({"wer": "Demo-Sitzung", "bis": "2099-01-01T10:00:00+01:00"}), encoding="utf-8")
    wb.kontext.aktualisieren()
    assert warte(lambda: "Wird gerade gebaut" in wb.ki_text.text() and "nicht eingetragen" in wb.ki_text.text(), 2)


def test_leer_ohne_bild_aber_mit_ki_arbeit(fenster, ws):
    from core.dienste import auftraege
    p, b, m, aid, ad = _demo(ws, bilder=(), glb=True, weg="skript")
    auftraege.bearbeitung_setzen(p, aid, "Demo-Sitzung", bis=60)
    wb = _werkbank(fenster, p, aid)
    assert wb.mitte_stapel.currentIndex() == 1
    assert wb.leer_titel.text() == "Wird gerade gebaut – du musst nichts tun."
    assert not wb.bildleiste.isVisibleTo(wb) and not wb.b_kneten.isEnabled() and not wb.b_kneten_neben.isEnabled()
    assert "KI-Sitzung mit Blender" in wb.kneten_info.text()                  # UI10: Skript – gebaut, nicht geknetet


def test_entscheiden_knopf_bei_wartet_auf_dich(fenster, ws):
    from core.dienste import auftraege
    p, b, m, aid, ad = _demo(ws, bilder=("foto.png",), glb=False)
    auftraege.status_setzen(p, aid, "abnahme")
    wb = _werkbank(fenster, p, aid)
    assert wb.b_a_entscheiden.isVisibleTo(wb) and not wb.b_a_frei.isVisibleTo(wb)
    wb.b_a_entscheiden.click()
    assert warte(lambda: wb.fenster.aktuelle_ansicht() == "abnahme", 2)


def test_ki_geben_legt_keinen_zweiten_auftrag_an(fenster, ws):
    from core.dienste import auftraege
    p, b, m, aid, ad = _demo(ws, bilder=("foto.png",), glb=False, weg="ki")
    wb = _werkbank(fenster, p, aid)
    wb.vorschau_uebernehmen()
    vorher = len(auftraege.liste(p))
    wb._uebergeben()
    assert len(auftraege.liste(p)) == vorher and aid in wb._uebergabe_dialog.satz
    wb._uebergabe_dialog.close()


def test_bildwechsel_sichert_aenderungen(fenster, ws):
    p, b, m, aid, ad = _drei(ws)
    wb = _werkbank(fenster, p, aid)
    md = wb.kontext.modell_dir()
    wb.anhang_arbeiten(str(ad / "ansicht_vorn.png"))
    wb.anhang_arbeiten(str(ad / "ansicht_seite.png"))
    wb.zeige_bild(md / "quellen" / "ansicht_vorn.png")
    wb._modus("pinsel")
    wb.canvas.strich([(20, 20), (120, 80)])
    assert wb.canvas.bild_geaendert
    wb.zeige_bild(md / "quellen" / "ansicht_seite.png")                     # weg vom bemalten Bild
    assert (md / "quellen" / "ansicht_vorn_bearbeitet.png").is_file()
    assert warte(lambda: _mj(p, b, m)["eingabe"] == "ansicht_vorn_bearbeitet.png", 2)   # Hauptbild bleibt das bemalte
    assert wb.im_editor() == md / "quellen" / "ansicht_seite.png"
    assert warte(lambda: str(md / "quellen" / "ansicht_vorn_bearbeitet.png") in wb.bildleiste.pfade(), 2)
