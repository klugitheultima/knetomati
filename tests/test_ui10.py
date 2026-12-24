"""UI10: Skript-Aufträge klar führen („Von KI bauen lassen“ statt „Jetzt kneten“) und vor ungeeigneten Bildern warnen
(Übersicht/Collage, Beschriftungsleiste, mehrere Objekte, sprechende Dateinamen).

Nur neutrale Demodaten (künstliche Bilder aus Rechtecken)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtGui import QGuiApplication

from tests.test_gui import _doppelklick, fenster, png, warte, ws  # noqa: F401
from tests.test_ui5 import _oeffne_auftraege
from tests.test_ui6 import _hash, _werkbank


# ---------------------------------------------------------------- künstliche Bilder
def collage(pfad: Path, breite=1500, hoehe=500, leiste=True) -> Path:
    """Breites Übersichtsbild: heller Grund, drei farbige „Objekte“ nebeneinander, oben eine dunkle Beschriftungsleiste."""
    im = Image.new("RGB", (breite, hoehe), (226, 226, 226))
    d = ImageDraw.Draw(im)
    oben = 0
    if leiste:
        oben = 56
        d.rectangle([0, 0, breite, oben - 1], fill=(30, 30, 36))
        x = 16
        for i in range(34):                                    # „Schrift“: kleine helle Kästchen in einer Zeile
            w = 8 + (i * 7) % 13
            d.rectangle([x, 18, x + w, 38], fill=(235, 235, 235))
            x += w + 6 + (12 if i % 6 == 5 else 0)
    for i, farbe in enumerate(((60, 90, 170), (170, 90, 60), (60, 160, 90))):
        x0 = 90 + i * 480
        d.rectangle([x0, oben + 70, x0 + 300, hoehe - 60], fill=farbe)
        d.rectangle([x0 + 60, oben + 110, x0 + 140, oben + 190], fill=(240, 240, 120))
    im.save(pfad)
    return pfad


def einzelobjekt(pfad: Path, groesse=(800, 700)) -> Path:
    """Ein Objekt mittig auf ruhigem Grund – so soll eine Knet-Eingabe aussehen."""
    im = Image.new("RGB", groesse, (210, 214, 220))
    d = ImageDraw.Draw(im)
    b, h = groesse
    d.rectangle([b * 0.3, h * 0.25, b * 0.7, h * 0.8], fill=(90, 100, 120))
    d.rectangle([b * 0.4, h * 0.15, b * 0.6, h * 0.3], fill=(120, 60, 60))     # Aufsatz, hängt am Körper
    d.ellipse([b * 0.25, h * 0.78, b * 0.75, h * 0.86], fill=(170, 173, 178))  # Schatten am Boden (gleicher Farbton, dunkler)
    im.save(pfad)
    return pfad


def felder(pfad: Path) -> Path:
    """Drei Bildfelder mit je eigenem Hintergrund (wie mehrere Renderansichten nebeneinander), Seitenverhältnis 2 : 1."""
    im = Image.new("RGB", (1200, 600), (0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, (hg, boden) in enumerate((((150, 155, 160), (190, 190, 185)), ((95, 95, 100), (120, 118, 110)), ((165, 170, 178), (200, 200, 196)))):
        x0 = i * 400
        d.rectangle([x0, 0, x0 + 399, 330], fill=hg)
        d.rectangle([x0, 331, x0 + 399, 599], fill=boden)
        d.rectangle([x0 + 140, 160, x0 + 260, 470], fill=(70, 75, 70))
    im.save(pfad)
    return pfad


def freigestellt(pfad: Path, inseln=2) -> Path:
    im = Image.new("RGBA", (600, 600), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([60, 150, 260, 450], fill=(120, 120, 140, 255))
    if inseln > 1:
        d.ellipse([340, 180, 540, 420], fill=(140, 90, 70, 255))
    im.save(pfad)
    return pfad


def _arten(p) -> set[str]:
    from core.dienste import bildcheck
    return {g["art"] for g in bildcheck.pruefen(p)["gruende"]}


# ---------------------------------------------------------------- Kern: Bildcheck
def test_collage_breit_mit_leiste_und_mehreren_objekten(ws):
    from core.dienste import bildcheck
    r = bildcheck.pruefen(collage(ws / "demo_bild.png"))
    assert r["warnen"] and r["verhaeltnis"] == 3.0
    assert {"breit", "leiste", "objekte"} <= {g["art"] for g in r["gruende"]}
    assert "name" not in {g["art"] for g in r["gruende"]}
    assert "TRELLIS braucht ein einzelnes Objekt" in r["text"] and "Zuschneiden" in r["text"]
    assert any("3 getrennte Objekte" in g["text"] for g in r["gruende"])
    assert any("3,0 : 1" in g["text"] for g in r["gruende"])


def test_einzelnes_objekt_bleibt_ohne_warnung(ws):
    from core.dienste import bildcheck
    for p in (einzelobjekt(ws / "objekt.png"), einzelobjekt(ws / "quer.png", (1400, 700)), png(ws / "flach.png"),
              freigestellt(ws / "frei_eins.png", inseln=1)):
        r = bildcheck.pruefen(p)
        assert not r["warnen"], (p.name, r["gruende"])
        assert r["text"] == ""


def test_leiste_und_objekte_auch_ohne_breites_format(ws):
    im = Image.open(collage(ws / "c.png", breite=1000, hoehe=600))
    im.save(ws / "c2.png")
    assert {"leiste", "objekte"} <= _arten(ws / "c2.png") and "breit" not in _arten(ws / "c2.png")
    collage(ws / "ohne.png", breite=1000, hoehe=600, leiste=False)
    assert "leiste" not in _arten(ws / "ohne.png") and "objekte" in _arten(ws / "ohne.png")


def test_dateinamen_und_hohes_format(ws):
    for n in ("Demo_Uebersicht.png", "übersicht_vorn.png", "teile_collage.png", "sprite_sheet.png", "schild_clips.png"):
        assert _arten(einzelobjekt(ws / n)) == {"name"}, n
    hoch = einzelobjekt(ws / "hoch.png", (300, 900))
    assert "breit" in _arten(hoch)
    from core.dienste import bildcheck
    assert "Sehr hohes Bild" in bildcheck.pruefen(hoch)["gruende"][0]["text"]


def test_bildfelder_werden_erkannt(ws):
    assert "felder" in _arten(felder(ws / "renders.png"))


def test_freistellung_zaehlt_inseln(ws):
    assert _arten(freigestellt(ws / "zwei.png", inseln=2)) == {"objekte"}
    from core.dienste import bildcheck
    assert "Freistellung" in bildcheck.pruefen(ws / "zwei.png")["gruende"][0]["text"]


def test_kaputtes_bild_meldet_fehler_ueber_kern(ws):
    from app import kern
    (ws / "kaputt.png").write_bytes(b"kein Bild")
    assert kern.wert("bildcheck.pruefen", str(ws / "kaputt.png"), standard=None) is None


# ---------------------------------------------------------------- Demo-Auftrag
def _auftrag(ws, weg="skript", bild="foto.png", art="flach"):
    from core.dienste import auftraege, projekte
    p = projekte.anlegen("Demoprojekt", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Zubehoer")
    m = projekte.modell_anlegen(p, b, "Demoschild")
    a = auftraege.anlegen(p, {"titel": "Demo-Schild", "bereich": b, "modell": m, "weg": weg, "absender": "Demo",
                              "beschreibung": "Ein Demoschild.", "anhaenge": [bild]})
    ad = auftraege.ordner(p, a["id"]) / "anhaenge"
    ad.mkdir(parents=True, exist_ok=True)
    {"flach": lambda f: png(f, "#557799"), "collage": collage, "objekt": einzelobjekt}[art](ad / bild)
    return p, b, m, a["id"], ad


# ---------------------------------------------------------------- Weg „Skript“: von KI bauen lassen
def test_skript_hauptaktion_ist_von_ki_bauen_lassen(fenster, ws):
    from core.dienste import auftraege
    p, b, m, aid, ad = _auftrag(ws)
    wb = _werkbank(fenster, p, aid)
    assert wb.skript_leiste.isVisibleTo(wb) and "baut eine KI mit Blender" in wb.skript_text.text()
    assert wb.b_ki_bauen.isVisibleTo(wb) and wb.b_ki_bauen.text() == "🤖 Von KI bauen lassen"
    assert not wb.b_kneten.isVisibleTo(wb) and wb.b_kneten_neben.isVisibleTo(wb)
    assert wb.b_kneten_neben.text().startswith("Trotzdem aus Bild kneten")
    assert not wb.b_uebergabe.isVisibleTo(wb) and not wb.b_a_frei.isVisibleTo(wb)
    wb.vorschau_uebernehmen()
    assert not wb.bereit_leiste.isVisibleTo(wb) or "Jetzt kneten" not in wb.bereit_text.text()
    QGuiApplication.clipboard().setText("")
    wb.b_ki_bauen.click()
    assert auftraege.lade(p, aid)["status"] == "freigegeben"
    notiz = QGuiApplication.clipboard().text()
    assert notiz.startswith(f"Prüf den Auftrag {aid} im Projekt Demoprojekt und bau ihn mit Blender.")
    assert f"Projekt: Demoprojekt ({p})" in notiz and f"Auftrag: {aid} – Demo-Schild" in notiz
    assert f"Pfad: {auftraege.ordner(p, aid)}" in notiz and "auftrag_bearbeitung" in notiz
    d = wb._ki_bau_dialog
    assert d is not None and d.isVisible() and d.feld_notiz.toPlainText() == notiz
    assert "Wird gerade gebaut" in d.text_weiter.text() and "Entscheiden" in d.text_weiter.text()
    d.accept()
    # danach: wartet auf die KI-Sitzung, Notiz noch mal kopieren geht
    assert warte(lambda: "wartet auf deine KI-Sitzung" in wb.skript_text.text(), 2)
    assert wb.b_skript_bauen.text() == "📋 Notiz kopieren" and wb.b_ki_bauen.text() == "📋 Übergabe-Notiz kopieren"
    QGuiApplication.clipboard().setText("")
    wb.b_skript_bauen.click()
    assert QGuiApplication.clipboard().text() == notiz and auftraege.lade(p, aid)["status"] == "freigegeben"
    wb._ki_bau_dialog.accept()
    # eine KI-Sitzung trägt sich ein: „Wird gebaut“ (schon seit UI7), die Skript-Leiste verschwindet
    auftraege.bearbeitung_setzen(p, aid, "Demo-Sitzung", bis=60)
    wb.kontext.aktualisieren()
    assert warte(lambda: wb.ki_hinweis.isVisibleTo(wb) and not wb.skript_leiste.isVisibleTo(wb), 2)
    assert "Wird gerade gebaut" in wb.ki_text.text()


def test_skript_leerzustand_knopf_gibt_frei_und_kopiert(fenster, ws):
    from core.dienste import auftraege
    p, b, m, aid, ad = _auftrag(ws)
    for f in ad.iterdir():
        f.unlink()                                                     # ohne Bild: Leerzustand
    wb = _werkbank(fenster, p, aid)
    assert wb.mitte_stapel.currentIndex() == 1 and wb.b_leer_frei.text() == "🤖 Von KI bauen lassen"
    assert wb.skript_leiste.isVisibleTo(wb)
    wb.b_leer_frei.click()
    assert auftraege.lade(p, aid)["status"] == "freigegeben" and aid in QGuiApplication.clipboard().text()
    wb._ki_bau_dialog.accept()


def test_skript_trotzdem_kneten_fragt_nach(fenster, ws, monkeypatch):
    from app.ui import ansicht_werkstatt
    p, b, m, aid, ad = _auftrag(ws)
    wb = _werkbank(fenster, p, aid)
    wb.vorschau_uebernehmen()
    fragen = []
    monkeypatch.setattr(ansicht_werkstatt, "skript_rueckfrage", lambda parent: fragen.append(1) or False)
    wb.b_kneten_neben.click()
    assert fragen == [1] and not wb.kontext.warteschlange.liste()            # Nein: nichts eingereiht
    monkeypatch.setattr(ansicht_werkstatt, "skript_rueckfrage", lambda parent: fragen.append(2) or True)
    wb.b_kneten_neben.click()
    assert fragen == [1, 2]
    jobs = wb.kontext.warteschlange.liste()
    assert jobs and Path(jobs[-1]["daten"]["bild"]).name == "foto.png"
    assert warte(lambda: all(j["status"] == "fertig" for j in wb.kontext.warteschlange.liste()), 5)


# ---------------------------------------------------------------- Bildwarnung in der Werkstatt
def test_bildwarnung_zeigt_sich_und_zuschneiden_oeffnet_das_werkzeug(fenster, ws):
    p, b, m, aid, ad = _auftrag(ws, weg="ki", bild="demo_ansichten.png", art="collage")
    vorher = _hash(ad / "demo_ansichten.png")
    wb = _werkbank(fenster, p, aid)
    assert wb._vorschau == ad / "demo_ansichten.png"
    assert wb.warn_leiste.isVisibleTo(wb) and "TRELLIS braucht ein einzelnes Objekt" in wb.warn_text.text()
    assert "Beschriftungsleiste" in wb.warn_text.text()
    wb.b_warn_zuschneiden.click()
    md = wb.kontext.modell_dir()
    assert wb._modus_name == "zuschneiden" and wb.werkzeuge["zuschneiden"].isChecked()
    assert (md / "quellen" / "demo_ansichten.png").is_file() and wb._vorschau is None       # für das Werkzeug übernommen
    assert _hash(ad / "demo_ansichten.png") == vorher                                       # Anhang unverändert
    assert wb.opt_titel.text() == "Zuschneiden"
    assert not wb.bereit_leiste.isVisibleTo(wb)                       # keine „Bild bereit“-Aufforderung neben der Warnung


def test_kneten_mit_collage_warnt_und_trotzdem_kneten_geht(fenster, ws):
    p, b, m, aid, ad = _auftrag(ws, weg="ki", bild="demo_ansichten.png", art="collage")
    wb = _werkbank(fenster, p, aid)
    wb.vorschau_uebernehmen()
    wb._kneten()
    d = wb._warn_dialog
    assert d is not None and d.isVisible() and not wb.kontext.warteschlange.liste()
    assert "TRELLIS braucht ein einzelnes Objekt" in d.text.text() and "demo_ansichten.png" in d.gruende.text()
    assert d.b_zuschneiden.isVisibleTo(d) and d.b_trotzdem.isVisibleTo(d) and d.b_ki.isVisibleTo(d)
    d.b_zuschneiden.click()                                            # 1. Zuschneiden: Werkzeug offen, nichts geknetet
    assert warte(lambda: wb._modus_name == "zuschneiden", 2) and not wb.kontext.warteschlange.liste()
    wb._kneten()
    wb._warn_dialog.b_trotzdem.click()                                 # 2. Trotzdem kneten: wird eingereiht
    assert warte(lambda: bool(wb.kontext.warteschlange.liste()), 2)
    assert Path(wb.kontext.warteschlange.liste()[-1]["daten"]["bild"]).name == "demo_ansichten.png"
    assert warte(lambda: all(j["status"] == "fertig" for j in wb.kontext.warteschlange.liste()), 5)


def test_skript_kneten_mit_collage_bietet_ki_bauen_an(fenster, ws, monkeypatch):
    from app.ui import ansicht_werkstatt
    from core.dienste import auftraege
    p, b, m, aid, ad = _auftrag(ws, weg="skript", bild="demo_ansichten.png", art="collage")
    wb = _werkbank(fenster, p, aid)
    assert not wb.warn_leiste.isVisibleTo(wb)                          # Skript: keine Knet-Warnung, solange nicht geknetet wird
    monkeypatch.setattr(ansicht_werkstatt, "skript_rueckfrage", lambda parent: True)
    wb.b_kneten_neben.click()
    d = wb._warn_dialog
    assert d is not None and d.b_ki.text() == "🤖 Von KI bauen lassen"
    d.b_ki.click()
    assert warte(lambda: auftraege.lade(p, aid)["status"] == "freigegeben", 2) and not wb.kontext.warteschlange.liste()
    wb._ki_bau_dialog.accept()


def test_einzelbild_knetet_ohne_rueckfrage(fenster, ws):
    p, b, m, aid, ad = _auftrag(ws, weg="ki", bild="objekt.png", art="objekt")
    wb = _werkbank(fenster, p, aid)
    assert not wb.warn_leiste.isVisibleTo(wb)
    wb.vorschau_uebernehmen()
    assert wb.bereit_leiste.isVisibleTo(wb) and "Bild bereit" in wb.bereit_text.text()
    wb._kneten()
    assert wb._warn_dialog is None and wb.kontext.warteschlange.liste()
    assert warte(lambda: all(j["status"] == "fertig" for j in wb.kontext.warteschlange.liste()), 5)


# ---------------------------------------------------------------- Auftragsliste
def test_auftragsliste_kennzeichnet_skript_und_doppelklick_erklaert(fenster, ws):
    from PySide6.QtWidgets import QLabel
    from core.dienste import auftraege
    p, b, m, aid, ad = _auftrag(ws)
    ki = auftraege.anlegen(p, {"titel": "Demo-Kiste", "bereich": b, "modell": "demokiste", "weg": "ki", "absender": "Demo"})
    av = _oeffne_auftraege(fenster, p)
    assert warte(lambda: aid in av._karten and ki["id"] in av._karten, 3)
    karte = av._karten[aid]
    weg = karte.findChild(QLabel, "karte_weg")
    assert weg.text() == "🤖 KI baut" and karte.findChild(QLabel, "karte_skript_hinweis") is not None
    assert "nicht aus dem Bild kneten" in karte.toolTip()
    andere = av._karten[ki["id"]]
    assert andere.findChild(QLabel, "karte_weg").text() == "KI knetet" and andere.findChild(QLabel, "karte_skript_hinweis") is None
    _doppelklick(karte)
    assert warte(lambda: fenster.aktuelle_ansicht() == "werkstatt", 3)
    wb = fenster.seiten["werkstatt"].werkbank
    assert warte(lambda: wb.skript_leiste.isVisibleTo(wb), 2)
    assert "Diesen Auftrag baut eine KI mit Blender – hier wird nichts geknetet." in wb.skript_text.text()
    assert "KI baut" in wb.a_status.text()
