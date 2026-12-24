"""UI6: Anhänge groß in der Werkstatt, Hauptbild als Vorschau im Editor, KI-Hinweis, Diktat verliert keinen Anfang.

Nur neutrale Demodaten."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PySide6.QtCore import Qt

from tests.test_gui import fenster, glb_wuerfel, png, warte, ws  # noqa: F401
from tests.test_ui5 import _oeffne_auftraege


def _hash(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _demo(ws, bilder=("ansicht_vorn.png", "ansicht_seite.png"), glb=True, weg="skript"):
    from core.dienste import auftraege, projekte
    p = projekte.anlegen("Demoprojekt", "dateien")["id"]
    b = projekte.bereich_anlegen(p, "Zubehoer")
    m = projekte.modell_anlegen(p, b, "Demokiste")
    namen = list(bilder) + (["bestand.glb"] if glb else [])
    a = auftraege.anlegen(p, {"titel": "Demo-Kiste", "bereich": b, "modell": m, "weg": weg, "absender": "Demo",
                              "beschreibung": "Eine Demokiste.", "anhaenge": namen})
    ad = auftraege.ordner(p, a["id"]) / "anhaenge"
    for i, n in enumerate(bilder):
        png(ad / n, ["#3366aa", "#aa6633", "#33aa66"][i % 3])
    if glb:
        glb_wuerfel(ad / "bestand.glb")
    return p, b, m, a["id"], ad


def _werkbank(fenster, p, aid):
    av = _oeffne_auftraege(fenster, p)
    assert av.in_werkstatt_oeffnen(av._auftrag(aid))
    assert warte(lambda: fenster.aktuelle_ansicht() == "werkstatt", 3)
    return fenster.seiten["werkstatt"].werkbank


# ---------------------------------------------------------------- Kern
def test_hauptbild_wahl():
    from app.ui.anhaenge import hauptbild
    b = lambda n: {"datei": n, "pfad": "/x/" + n, "art": "bild"}  # noqa: E731
    g = {"datei": "a.glb", "pfad": "/x/a.glb", "art": "3d"}
    assert hauptbild([b("foto.jpg"), g])["datei"] == "foto.jpg"                       # das einzige Bild
    assert hauptbild([b("seite.png"), b("referenz.png")])["datei"] == "referenz.png"  # klar benannt
    assert hauptbild([b("front_ref.jpg"), b("detail.jpg")])["datei"] == "front_ref.jpg"
    assert hauptbild([b("eins.png"), b("zwei.png")]) is None                          # gleichwertig: Timo wählt
    assert hauptbild([b("referenz_a.png"), b("referenz_b.png")]) is None
    assert hauptbild([b("preferenzen.png"), b("x.png")]) is None                      # kein Treffer mitten im Wort
    assert hauptbild([g]) is None


def test_glb_vorschau_wird_gezeichnet(ws):
    from PySide6.QtGui import QColor
    from app.ui.anhaenge import glb_bild
    glb_wuerfel(ws / "w.glb")
    img = glb_bild(ws / "w.glb", 200, 140)
    assert img is not None and (img.width(), img.height()) == (200, 140)
    hg = QColor("#1a1230").rgb()
    assert img.pixel(100, 70) != hg and img.pixel(2, 2) == hg                         # Würfel in der Mitte, Rand frei
    (ws / "kaputt.glb").write_bytes(b"glTF kaputt")
    assert glb_bild(ws / "kaputt.glb") is None


def test_ki_bearbeitung_aus_feld_status_und_wach_sperren(ws):
    from core import pfade
    from core.dienste import auftraege
    p, b, m, aid, ad = _demo(ws)
    a = auftraege.lade(p, aid)
    assert auftraege.ki_bearbeitung(a, sperren=[])["stufe"] == ""
    wach = pfade.werkstatt() / "wach"
    wach.mkdir(parents=True)
    (wach / "demo1.json").write_text(json.dumps({"wer": "Demo-Sitzung", "seit": "2026-01-01T10:00:00+01:00",
                                                 "bis": "2099-01-01T10:00:00+01:00"}), encoding="utf-8")
    (wach / "alt.json").write_text(json.dumps({"wer": "Alt", "seit": "2020-01-01T10:00:00+01:00",
                                               "bis": "2020-01-01T11:00:00+01:00"}), encoding="utf-8")
    info = auftraege.ki_bearbeitung(a)
    assert info["stufe"] == "allgemein" and info["wer"] == ["Demo-Sitzung"]              # abgelaufene Sperre zählt nicht
    a = auftraege.bearbeitung_setzen(p, aid, "Demo-Sitzung", bis=30)
    assert a["bearbeitung"]["wer"] == "Demo-Sitzung" and a["status"] == "eingang"        # Status bleibt
    info = auftraege.ki_bearbeitung(auftraege.lade(p, aid), sperren=[])
    assert info["stufe"] == "auftrag" and info["wer"] == ["Demo-Sitzung"] and info["seit"]
    a = auftraege.bearbeitung_beenden(p, aid)
    assert "bearbeitung" not in a
    auftraege.status_setzen(p, aid, "in_arbeit")
    assert auftraege.ki_bearbeitung(auftraege.lade(p, aid), sperren=[])["stufe"] == "auftrag"   # Skript + in Arbeit
    auftraege.status_setzen(p, aid, "abnahme")
    assert auftraege.ki_bearbeitung(auftraege.lade(p, aid))["stufe"] == ""                # fertig: kein Hinweis


def test_mcp_auftrag_bearbeitung(ws):
    import mcp_server
    from core.dienste import auftraege
    p, b, m, aid, ad = _demo(ws)

    def ruf(**args):
        r = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": "auftrag_bearbeitung", "arguments": {"projekt": p, "auftrag_id": aid, **args}}})
        return r["result"]
    assert not ruf(wer="Demo-Sitzung", bis=10).get("isError")
    assert auftraege.lade(p, aid)["bearbeitung"]["wer"] == "Demo-Sitzung"
    ruf(fertig=True)
    assert "bearbeitung" not in auftraege.lade(p, aid)


# ---------------------------------------------------------------- Galerie in der Werkstatt
def test_mehrere_bilder_zeigen_die_galerie_gross(fenster, ws):
    p, b, m, aid, ad = _demo(ws)
    wb = _werkbank(fenster, p, aid)
    # UI7: zwei gleichwertige Bilder – das erste steht gleich als Vorschau im Editor, die Galerie ist einen Klick entfernt
    assert wb.mitte_stapel.currentIndex() == 0 and wb._vorschau == ad / "ansicht_vorn.png"
    wb.b_vorschau_alle.click()
    assert wb.mitte_stapel.currentIndex() == 1 and wb.galerie.isVisibleTo(wb) and wb.leer_titel.text() == "Anhänge vom Auftrag"
    k = wb.galerie.kacheln
    assert [Path(x).name for x in k] == ["ansicht_vorn.png", "ansicht_seite.png", "bestand.glb"]
    vorn = k[str(ad / "ansicht_vorn.png")]
    assert not vorn.bild.pixmap().isNull() and vorn.bild.width() >= 280               # groß, nicht 36 px
    assert set(vorn.knoepfe) == {"arbeiten", "ansehen"} and "Damit arbeiten" in vorn.knoepfe["arbeiten"].text()
    g = k[str(ad / "bestand.glb")]
    assert set(g.knoepfe) == {"ansehen", "vergleich"}
    assert "In 3D ansehen" in g.knoepfe["ansehen"].text() and "Als Vergleich übernehmen" in g.knoepfe["vergleich"].text()
    assert warte(lambda: g.bild.pixmap() is not None and not g.bild.pixmap().isNull(), 5)   # 3D-Vorschau gerendert
    assert "200 × 160 px" in " ".join(lbl.text() for lbl in vorn.findChildren(type(vorn.name)))
    assert not wb.vorschau_leiste.isVisibleTo(wb) and wb.b_galerie_zurueck.isVisibleTo(wb)


def test_damit_arbeiten_kopiert_und_oeffnet_den_editor(fenster, ws):
    from core.dienste import projekte
    p, b, m, aid, ad = _demo(ws)
    vorher = {f.name: _hash(f) for f in ad.iterdir()}
    wb = _werkbank(fenster, p, aid)
    md = projekte.modell_pfad(p, b, m)
    assert not list((md / "quellen").glob("*.png"))                                  # nur ansehen: nichts kopiert
    wb.galerie.kacheln[str(ad / "ansicht_seite.png")].knoepfe["arbeiten"].click()
    assert warte(lambda: wb.canvas.hat_bild() and wb.mitte_stapel.currentIndex() == 0, 3)
    assert wb._pfad == md / "quellen" / "ansicht_seite.png"
    q = json.loads((md / "quellen" / "quellen.json").read_text(encoding="utf-8"))
    assert [x["datei"] for x in q] == ["ansicht_seite.png"] and q[0]["lizenz"] == "von Projekt geliefert"
    assert json.loads((md / "modell.json").read_text(encoding="utf-8"))["eingabe"] == "ansicht_seite.png"
    assert {f.name: _hash(f) for f in ad.iterdir()} == vorher                         # Anhänge unverändert
    # Galerie bleibt erreichbar, das übernommene Bild ist markiert
    assert wb.b_anhaenge.isVisibleTo(wb) and "Anhänge (3)" in wb.b_anhaenge.text()
    wb.b_anhaenge.click()
    assert wb.mitte_stapel.currentIndex() == 1 and wb.b_galerie_zurueck.isVisibleTo(wb)
    assert wb.leer_titel.text() == "Anhänge vom Auftrag"
    assert warte(lambda: wb.galerie.kacheln[str(ad / "ansicht_seite.png")].marke.isVisibleTo(wb), 2)
    wb.b_galerie_zurueck.click()
    assert wb.mitte_stapel.currentIndex() == 0
    wb.werkzeuge["markieren"].click()                                                # Editor-Werkzeuge gehen sofort
    assert wb.canvas.modus == "markieren"


def test_glb_ansehen_und_als_vergleich(fenster, ws):
    from core.dienste import projekte
    p, b, m, aid, ad = _demo(ws)
    wb = _werkbank(fenster, p, aid)
    wb.zeige_galerie(True)
    g = wb.galerie.kacheln[str(ad / "bestand.glb")]
    g.knoepfe["ansehen"].click()
    assert wb._anh_dialog is not None and wb._anh_dialog.art == "3d"
    wb._anh_dialog.accept()
    warte(sek=0.2)
    wb.galerie.kacheln[str(ad / "bestand.glb")].knoepfe["vergleich"].click()
    md = projekte.modell_pfad(p, b, m)
    q = json.loads((md / "quellen" / "quellen.json").read_text(encoding="utf-8"))
    assert q[0]["datei"] == "bestand.glb" and q[0]["art"] == "fremd_asset"
    assert warte(lambda: wb.mitte_stapel.currentIndex() == 1, 2)                     # Galerie bleibt offen
    assert wb._vorschau == ad / "ansicht_vorn.png"                                   # das Bild im Editor bleibt Vorschau


# ---------------------------------------------------------------- ein Hauptbild: gleich im Editor, übernommen erst bei Aktion
def test_hauptbild_als_vorschau_und_uebernahme_beim_werkzeug(fenster, ws):
    from core.dienste import projekte
    p, b, m, aid, ad = _demo(ws, bilder=("detail.png", "referenz.png"))
    wb = _werkbank(fenster, p, aid)
    md = projekte.modell_pfad(p, b, m)
    assert wb.mitte_stapel.currentIndex() == 0 and wb._vorschau == ad / "referenz.png" and wb.canvas.hat_bild()
    assert wb.vorschau_leiste.isVisibleTo(wb) and "referenz.png" in wb.vorschau_text.text()
    assert wb.b_vorschau_alle.isVisibleTo(wb) and "(3)" in wb.b_vorschau_alle.text()
    wb.canvas.zoom *= 2                                                              # nur schauen (zoomen) kopiert nichts
    wb.neu_laden()
    assert not (md / "quellen" / "referenz.png").exists() and wb._vorschau is not None
    assert "★ Hauptbild" in wb.galerie.kacheln[str(ad / "referenz.png")].marke.text()
    wb.b_vorschau_alle.click()
    assert wb.mitte_stapel.currentIndex() == 1 and wb.b_galerie_zurueck.isVisibleTo(wb)
    wb.b_galerie_zurueck.click()
    assert wb.mitte_stapel.currentIndex() == 0
    wb.werkzeuge["zuschneiden"].click()                                              # erste Aktion: jetzt übernehmen
    assert (md / "quellen" / "referenz.png").is_file() and wb._vorschau is None
    assert wb._pfad == md / "quellen" / "referenz.png" and wb.canvas.modus == "zuschneiden"
    assert wb.werkzeuge["zuschneiden"].isChecked() and not wb.vorschau_leiste.isVisibleTo(wb)


def test_einziges_bild_damit_arbeiten_aus_der_leiste(fenster, ws):
    from core.dienste import projekte
    p, b, m, aid, ad = _demo(ws, bilder=("foto.png",), glb=False)
    wb = _werkbank(fenster, p, aid)
    assert wb._vorschau == ad / "foto.png" and not wb.b_vorschau_alle.isVisibleTo(wb)   # nur ein Anhang: kein „Alle“
    wb.b_vorschau_nehmen.click()
    md = projekte.modell_pfad(p, b, m)
    assert (md / "quellen" / "foto.png").is_file() and wb._pfad == md / "quellen" / "foto.png"


# ---------------------------------------------------------------- KI-Hinweis
def test_ki_hinweis_allgemein_und_genau(fenster, ws):
    from core import pfade
    from core.dienste import auftraege
    p, b, m, aid, ad = _demo(ws)
    wb = _werkbank(fenster, p, aid)
    assert not wb.ki_hinweis.isVisibleTo(wb)
    wach = pfade.werkstatt() / "wach"
    wach.mkdir(parents=True, exist_ok=True)
    (wach / "demo.json").write_text(json.dumps({"wer": "Demo-Sitzung", "seit": "2026-01-01T10:00:00+01:00",
                                                "bis": "2099-01-01T10:00:00+01:00"}), encoding="utf-8")
    wb._ki_hinweis_neu()
    # UI7: Weg „Skript“ und eine aktive KI-Sitzung – klare Botschaft, ehrlich, dass die Zuordnung fehlt
    assert wb.ki_hinweis.isVisibleTo(wb) and "Wird gerade gebaut – du musst nichts tun." in wb.ki_text.text()
    assert "Demo-Sitzung" in wb.ki_text.text() and "nicht eingetragen" in wb.ki_text.text()
    auftraege.bearbeitung_setzen(p, aid, "Demo-Sitzung", bis=60)
    fenster.kontext.aktualisieren()
    assert warte(lambda: "Demo-Sitzung baut das Modell seit" in wb.ki_text.text(), 2)
    assert "Wird gerade gebaut – du musst nichts tun." in wb.ki_text.text()
    wb.galerie.kacheln[str(ad / "ansicht_vorn.png")].knoepfe["arbeiten"].click()
    assert warte(lambda: wb.mitte_stapel.currentIndex() == 0, 2) and wb.ki_hinweis.isVisibleTo(wb)   # auch über dem Bild


def test_ki_hinweis_nicht_bei_ki_weg_ohne_zuordnung(fenster, ws):
    from core import pfade
    p, b, m, aid, ad = _demo(ws, weg="ki")
    wach = pfade.werkstatt() / "wach"
    wach.mkdir(parents=True, exist_ok=True)
    (wach / "demo.json").write_text(json.dumps({"wer": "Demo-Sitzung", "bis": "2099-01-01T10:00:00+01:00"}), encoding="utf-8")
    wb = _werkbank(fenster, p, aid)
    assert not wb.ki_hinweis.isVisibleTo(wb)


# ---------------------------------------------------------------- Diktat
class _LangsamesMikro:
    """Attrappe: Mikrofon braucht etwas, bis es offen ist; erkannt wird ein fester Satz."""

    def __init__(self):
        import threading
        self.offen = threading.Event()
        self.gestoppt = False
        self._modell = object()

    def verfuegbar(self):
        return True, "bereit"

    def start(self):
        import time
        time.sleep(0.4)
        self.offen.set()

    def stop(self):
        assert self.offen.is_set()                       # nie anhalten, bevor die Aufnahme lief
        self.gestoppt = True
        return "und der Rest"


def test_diktat_sagt_erst_sprich_jetzt_wenn_das_mikro_offen_ist(fenster, monkeypatch):
    from PySide6.QtWidgets import QPlainTextEdit
    import app.ui.diktat_knopf as dk
    m = _LangsamesMikro()
    monkeypatch.setattr(dk, "_diktat", m)
    z = QPlainTextEdit()
    z.setPlainText("Ich weiß nicht")
    k = dk.DiktatKnopf(z)
    k.setChecked(True)
    assert "geöffnet" in k.toolTip() and "sprich jetzt" not in k.toolTip()
    assert warte(lambda: "sprich jetzt" in k.toolTip(), 3)
    k.setChecked(False)
    assert warte(lambda: m.gestoppt and z.toPlainText() == "Ich weiß nicht und der Rest", 3)


def test_diktat_frueh_gestoppt_wartet_aufs_mikro(fenster, monkeypatch):
    from PySide6.QtWidgets import QPlainTextEdit
    import app.ui.diktat_knopf as dk
    m = _LangsamesMikro()
    monkeypatch.setattr(dk, "_diktat", m)
    z = QPlainTextEdit()
    k = dk.DiktatKnopf(z)
    k.setChecked(True)
    k.setChecked(False)                                  # sofort wieder aus – früher: stop() lief ins Leere, Aufnahme lief weiter
    assert warte(lambda: m.gestoppt and z.toPlainText() == "und der Rest", 3)
    assert k.isEnabled() and k.text() == "🎤"


def test_diktat_ueberschreibt_keine_markierung(fenster):
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QPlainTextEdit
    from app.ui.diktat_knopf import DiktatKnopf
    z = QPlainTextEdit()
    z.setPlainText("Anfang vom Satz")
    c = z.textCursor()
    c.select(QTextCursor.Document)                       # alles markiert (z. B. nach Strg+A)
    z.setTextCursor(c)
    DiktatKnopf(z)._einfuegen("Ende vom Satz")
    assert z.toPlainText() == "Anfang vom Satz Ende vom Satz"
