"""VL1: „📦 Vorab liefern – weiter verbessern“. Eine Version geht vorab ans Spiel (Lieferung wie sonst, Manifest mit
``vorab: true``), das Modell bleibt in Arbeit (Auftrag und Modell „vorab“). Neue Versionen kommen mit „📦 Vorab-Lieferung
aktualisieren“ / „✓ Fertig – endgültig liefern“ zum Entscheiden. Nur neutrale Demodaten (Temp-Werkstatt, Würfel-GLB)."""

from __future__ import annotations

import json

from tests.test_gui import _auswahl, fenster, glb_wuerfel, png, warte, ws  # noqa: F401
from tests.test_ui12 import _modell, _projekt


def _neue_version(pid, b, m, status="abnahme"):
    """Nächste Version (wie von der KI abgelegt)."""
    from core.dienste import projekte, versionen
    n, vd = projekte.neue_version(pid, b, m)
    glb_wuerfel(vd / "modell.glb")
    (vd / "vorschau").mkdir(exist_ok=True)
    png(vd / "vorschau" / "ansicht_0.png")
    versionen.manifest_schreiben(vd, {"modell": m, "version": n, "quelle": "skript", "dreiecke": 12, "masse_m": [1, 1, 1],
                                      "materialien": [], "parameter": {}, "lizenz": {"art": "eigen", "hinweise": []},
                                      "status": status})
    return n, vd


def _fall(ws):
    """Projekt mit Modell „kiste“ (v1 wartet) und einem Auftrag im Status „abnahme“."""
    from core.dienste import auftraege, projekte
    pid, b = _projekt()
    m = _modell(pid, b, "kiste", status="abnahme")
    a = auftraege.anlegen(pid, {"titel": "Kiste", "bereich": b, "modell": m, "weg": "skript"})
    auftraege.status_setzen(pid, a["id"], "abnahme", "v1 fertig")
    return pid, b, m, a["id"], projekte.version_pfad(pid, b, m, 1)


def _vorab_kern(pid, b, m, n, vd, wuensche=False):
    from core.dienste import lieferung, versionen
    versionen.manifest_aendern(vd, status="abgenommen")
    return lieferung.bereitstellen(pid, b, m, n, vorab=True, wuensche=wuensche)


# ---------------------------------------------------------------------------------------------- Kern
def test_vorab_liefern_haelt_modell_offen(ws):
    from core.dienste import auftraege, lieferung, projekte, versionen
    pid, b, m, aid, vd = _fall(ws)
    alt = auftraege.anlegen(pid, {"titel": "Kiste alt", "bereich": b, "modell": m, "weg": "skript"})
    auftraege.aendern(pid, alt["id"], erstellt="2000-01-01T00:00:00+00:00")       # älterer offener Auftrag desselben Modells
    auftraege.status_setzen(pid, alt["id"], "abnahme", "alt")
    ziel = _vorab_kern(pid, b, m, 1, vd)
    assert (ziel / "modell.glb").is_file() and (ziel / "pruefsummen.sha256").is_file()
    assert json.loads((ziel / "manifest.json").read_text(encoding="utf-8"))["vorab"] is True
    man = versionen.manifest_lesen(vd)
    assert man["status"] == "abgenommen" and man["vorab"] is True and "weitere folgen" in man["vorab_hinweis"]
    assert "kiste v1" in (projekte.projekt_pfad(pid) / "CREDITS.md").read_text(encoding="utf-8")
    a = auftraege.lade(pid, aid)
    assert a["status"] == "vorab" and a["vorab_version"] == 1 and not a.get("vorab_wuensche")
    assert auftraege.lade(pid, alt["id"])["status"] == "zusammengefuehrt"          # ein führender Auftrag pro Modell
    assert projekte.modell_lade(pid, b, m)["status"] == "vorab"
    assert lieferung.vorab_stand(pid, m)["version"] == 1 and lieferung.vorab_modelle(pid) == {m: lieferung.vorab_stand(pid, m)}
    assert auftraege.fuehrender(pid, b, m)["id"] == aid                            # „vorab“ ist offen
    assert [e["vorab"] for e in lieferung.liste(pid)] == [True]
    # ohne Wünsche: keine Arbeit für die KI
    assert not [e for e in auftraege.ki_warteschlange([pid])["als_naechstes"] if e["id"] == aid]


def test_neue_version_aktualisieren_und_endgueltig(ws):
    from core.dienste import auftraege, lieferung, projekte, versionen
    pid, b, m, aid, vd = _fall(ws)
    _vorab_kern(pid, b, m, 1, vd, wuensche=True)
    assert auftraege.lade(pid, aid)["vorab_wuensche"] is True
    auftraege.status_setzen(pid, aid, "in_arbeit", "KI baut weiter")              # Worker: in_arbeit löscht die Wunsch-Marke
    assert "vorab_wuensche" not in auftraege.lade(pid, aid)
    n2, vd2 = _neue_version(pid, b, m)
    auftraege.status_setzen(pid, aid, "abnahme", f"v{n2} zur Abnahme bereit")
    # Vorab-Lieferung aktualisieren: v2 wird die neue Vorabfassung
    versionen.markierung_hinzu(vd2, "Deckel runder", [0, 1, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    _vorab_kern(pid, b, m, n2, vd2)
    assert lieferung.vorab_stand(pid, m)["version"] == 2 and auftraege.lade(pid, aid)["vorab_version"] == 2
    # Fertig – endgültig: v3 normal liefern schließt alles ab
    n3, vd3 = _neue_version(pid, b, m)
    auftraege.status_setzen(pid, aid, "abnahme", f"v{n3} zur Abnahme bereit")
    versionen.manifest_aendern(vd3, status="abgenommen")
    lieferung.bereitstellen(pid, b, m, n3)
    assert auftraege.lade(pid, aid)["status"] == "bereitgestellt" and lieferung.vorab_stand(pid, m) is None
    assert projekte.modell_lade(pid, b, m)["status"] == "bereitgestellt"
    assert versionen.manifest_lesen(vd2)["vorab_abgeschlossen"] is True          # alte Vorab-Wünsche zählen nicht mehr
    from app.ui import entscheidung
    assert not entscheidung.offene_anmerkungen(vd2.parent.parent)
    # Zurücknehmen der endgültigen Lieferung: das Spiel hat wieder v2 vorab
    lieferung.zuruecknehmen(pid, b, m, n3)
    assert lieferung.vorab_stand(pid, m)["version"] == 2 and versionen.manifest_lesen(vd2)["vorab_abgeschlossen"] is False
    assert [t for _n, t in entscheidung.offene_anmerkungen(vd2.parent.parent)] == ["1) Deckel runder"]


def test_vorab_zuruecknehmen_und_doch_fertig(ws):
    from core.dienste import auftraege, lieferung, projekte, versionen
    pid, b, m, aid, vd = _fall(ws)
    _vorab_kern(pid, b, m, 1, vd)
    r = lieferung.zuruecknehmen(pid, b, m, 1)
    assert r["auftrag"] == aid and auftraege.lade(pid, aid)["status"] == "abnahme"
    assert versionen.manifest_lesen(vd)["status"] == "abnahme" and versionen.manifest_lesen(vd)["vorab"] is False
    assert not lieferung.liste(pid) and projekte.modell_lade(pid, b, m)["status"] == "abnahme"
    _vorab_kern(pid, b, m, 1, vd)
    lieferung.bereitstellen(pid, b, m, 1)                                          # „Doch fertig“: dieselbe Version endgültig
    assert versionen.manifest_lesen(vd)["vorab"] is False and lieferung.vorab_stand(pid, m) is None
    assert auftraege.lade(pid, aid)["status"] == "bereitgestellt"


def test_warteschlange_reihenfolge_regel4(ws):
    from core.dienste import auftraege
    pid, b, m, aid, vd = _fall(ws)
    _vorab_kern(pid, b, m, 1, vd, wuensche=True)
    eingang = auftraege.anlegen(pid, {"titel": "Eingang", "bereich": b, "weg": "skript"})
    frei = auftraege.anlegen(pid, {"titel": "Frei", "bereich": b, "weg": "skript"})
    auftraege.status_setzen(pid, frei["id"], "freigegeben")
    zur = auftraege.anlegen(pid, {"titel": "Zurück", "bereich": b, "weg": "skript"})
    auftraege.status_setzen(pid, zur["id"], "zurueck", "bitte nachbessern")
    reihe = [e["id"] for e in auftraege.ki_warteschlange([pid])["als_naechstes"]]
    assert reihe == [zur["id"], aid, frei["id"], eingang["id"]]


def test_paket_und_lieferhinweis_tragen_vorab(ws):
    from core.dienste import pakete
    pid, b, m, aid, vd = _fall(ws)
    _vorab_kern(pid, b, m, 1, vd)
    besch = pakete.beschreibung(pid, m, 1)
    assert besch["vorab"] is True and "Teile/Maße können sich noch ändern" in besch["vorab_hinweis"]
    zipdatei = pakete.paket_bauen(pid, m, 1)
    assert pakete.paket_pruefen(zipdatei)["ok"]


def test_chat_statustexte(ws):
    from core.dienste import auftraege, chat
    pid, b, m, aid, vd = _fall(ws)
    _vorab_kern(pid, b, m, 1, vd)
    texte = [x["text"] for x in chat.lesen(pid)]
    assert any(t.startswith("📦 v1 vorab geliefert – Kiste") and "ruht, bis Timo Wünsche schickt" in t for t in texte)
    chat.schreiben(pid, "timo", "Deckel runder", name="Timo", bezug={"bereich": b, "modell": m, "version": 1},
                   art="wunsch", braucht_antwort=True)
    auftraege.status_setzen(pid, aid, "vorab", "Deckel runder", vorab_wuensche=True)
    assert chat.lesen(pid)[-1]["text"].startswith("📦 Neue Wünsche zur Vorab-Fassung an die KI – Kiste")
    assert auftraege.lade(pid, aid)["vorab_wuensche"] is True
    from core.dienste import runden
    assert "vorab" in runden.URTEILE


def test_mcp_zeigt_vorab_kann_es_aber_nicht_setzen(ws):
    import mcp_server
    from core.dienste import chat
    pid, b, m, aid, vd = _fall(ws)
    _vorab_kern(pid, b, m, 1, vd, wuensche=True)
    chat.schreiben(pid, "timo", "Deckel runder", name="Timo", bezug={"bereich": b, "modell": m, "version": 1, "auftrag": aid},
                   art="wunsch", braucht_antwort=True)

    def rufe(name, **args):
        r = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": name, "arguments": args}})["result"]
        assert not r.get("isError"), r
        return json.loads(r["content"][0]["text"])

    o = rufe("chat_offen", projekt=pid, bilder=False)
    assert o["vorab"] == [{"projekt": pid, "auftrag": aid, "titel": "Kiste", "bereich": b, "modell": m, "version": 1,
                           "wuensche": True}] and "nur Timo" in o["vorab_hinweis"]
    assert [a["status"] for a in rufe("auftraege", projekt=pid, status="vorab")] == ["vorab"]
    assert "vorab" in mcp_server.INSTRUCTIONS and "nur Timo" in mcp_server.INSTRUCTIONS
    # Kein Werkzeug liefert oder setzt „vorab“: weder ein Liefer-/Statuswerkzeug noch ein Status-Enum mit „vorab“
    namen = [t[0] for t in mcp_server.TOOLS]
    assert not [n for n in namen if "liefern" in n or "bereitstell" in n or n in ("auftrag_status", "abnehmen")]
    assert "vorab" not in json.dumps([t[2] for t in mcp_server.TOOLS])


# ---------------------------------------------------------------------------------------------- Oberfläche
def test_3d_vorab_liefern_mit_wuenschen(fenster, ws):
    from core.dienste import auftraege, chat, lieferung, projekte, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    a = auftraege.anlegen(pid, {"titel": "Axt", "bereich": b, "modell": m, "weg": "ki"})
    auftraege.status_setzen(pid, a["id"], "abnahme")
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.neu()
    assert s.b_vorab.isVisibleTo(s) and s.b_vorab.titel.text() == "📦  Vorab liefern – weiter verbessern"
    assert s.b_ok.titel.text() == "✓  Passt so – abnehmen"
    s.anmerkung.setPlainText("Griff dünner")
    s._vorab_liefern()
    assert versionen.manifest_lesen(vd)["status"] == "abgenommen" and versionen.manifest_lesen(vd)["vorab"] is True
    assert lieferung.vorab_stand(pid, m)["version"] == n
    aa = auftraege.lade(pid, a["id"])
    assert aa["status"] == "vorab" and aa["vorab_wuensche"] is True
    assert projekte.modell_lade(pid, b, m)["status"] == "vorab"
    wunsch = [x for x in chat.lesen(pid) if x.get("art") == "wunsch"]
    assert len(wunsch) == 1 and wunsch[0]["text"].endswith("Griff dünner") and wunsch[0]["braucht_antwort"]
    assert s.box_fertig.isVisibleTo(s) and "Vorab geliefert" in s.status_hinweis.text()
    assert s.b_vorab_wuensche.isVisibleTo(s) and s.b_endgueltig.isVisibleTo(s)
    assert "Spiel hat v1 (vorab)" in s.liefer_karte.text()
    # neue Version: Knöpfe „Vorab-Lieferung aktualisieren“ / „Fertig – endgültig liefern“
    n2, _vd2 = _neue_version(pid, b, m)
    auftraege.status_setzen(pid, a["id"], "abnahme", "v2 zur Abnahme bereit")
    fenster.kontext.aktualisieren()
    fenster.kontext.waehle(b, m, n2)
    s.neu()
    assert s.b_ok.titel.text() == "✓  Fertig – endgültig liefern"
    assert s.b_vorab.titel.text() == "📦  Vorab-Lieferung aktualisieren"
    assert "Spiel hat v1 (vorab)" in s.status_hinweis.text()
    s._abnehmen()                                                                   # „Fertig“ = normal liefern
    assert auftraege.lade(pid, a["id"])["status"] == "bereitgestellt" and lieferung.vorab_stand(pid, m) is None


def test_3d_doch_fertig_und_spaetere_wuensche(fenster, ws, monkeypatch):
    from core.dienste import auftraege, lieferung, versionen
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.neu()
    s._vorab_liefern()                                                              # ohne Wünsche, ohne Auftrag
    assert lieferung.vorab_stand(pid, m)["version"] == n and not auftraege.liste(pid)
    s.anmerkung.setPlainText("Klinge breiter")
    s._vorab_wuensche()                                                            # später Wünsche: Auftrag entsteht
    a = auftraege.liste(pid)
    assert len(a) == 1 and a[0]["status"] == "vorab" and a[0]["vorab_wuensche"] is True
    monkeypatch.setattr(s, "_bestaetigen", lambda *x, **y: True)
    s._endgueltig_liefern()
    assert lieferung.vorab_stand(pid, m) is None and versionen.manifest_lesen(vd)["vorab"] is False
    assert auftraege.lade(pid, a[0]["id"])["status"] == "bereitgestellt"
    assert not s.b_vorab_wuensche.isVisibleTo(s) and "Abgenommen" in s.status_hinweis.text()


def test_entscheiden_knopf_und_gruppe(fenster, ws):
    from app import merker
    from core.dienste import auftraege, lieferung, versionen
    pid, b = _projekt()
    m = _modell(pid, b, "kiste", status="abnahme")
    _modell(pid, b, "fertig", status="abgenommen", alter=50)
    a = auftraege.anlegen(pid, {"titel": "Kiste", "bereich": b, "modell": m, "weg": "skript"})
    auftraege.status_setzen(pid, a["id"], "abnahme")
    merker.setze("entscheiden_filter", {"arten": ["zurueck", "abgenommen", "bereitgestellt", "verworfen"]})  # alter Filter
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    fenster.zeige("abnahme")
    e = fenster.seiten["abnahme"]
    e.waehle(b, m)
    warte(sek=0.2)
    vs = e.vorschau
    assert vs.b_vorab.isVisibleTo(vs) and vs.b_vorab.titel.text() == "📦  Vorab liefern – weiter verbessern"
    e._vorab()
    warte(sek=0.2)
    assert lieferung.vorab_stand(pid, m)["version"] == 1 and auftraege.lade(pid, a["id"])["status"] == "vorab"
    assert e.filter.chips["vorab"].isChecked() and e.filter.chips["vorab"].text() == "🔄 Vorab geliefert (1)"
    assert e.vorab_titel.isVisibleTo(e) and e.vorab_titel.text() == "🔄 Vorab geliefert – in Arbeit"
    kachel = e.vorab.findChildren(type(e._fertig_kacheln[0]))
    assert len(kachel) == 1 and "Spiel hat v1 (vorab)" in kachel[0].toolTip()
    assert "in Arbeit: wartet auf deine Wünsche" in kachel[0].toolTip()
    assert [v["art"] for v in e._fertige].count("vorab") == 1
    # neue Version: in „Wartet auf dich“ mit den Aktualisieren-Knöpfen
    n2, _vd2 = _neue_version(pid, b, m)
    k.aktualisieren()
    e.waehle(b, m)
    warte(sek=0.2)
    assert vs.b_nehmen.titel.text() == "✓  Fertig – endgültig liefern"
    assert vs.b_vorab.titel.text() == "📦  Vorab-Lieferung aktualisieren"
    assert "Spiel hat v1 (vorab)" in vs.unter.text()
    versionen.markierung_hinzu(_vd2, "Deckel runder", [0, 1, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    k.aktualisieren()
    e.waehle(b, m)
    e._vorab()
    assert lieferung.vorab_stand(pid, m)["version"] == n2
    aa = auftraege.lade(pid, a["id"])
    assert aa["status"] == "vorab" and aa["vorab_wuensche"] is True and aa["vorab_version"] == n2


def test_tafel_baum_und_braucht_dich(fenster, ws):
    from app.ui import braucht_dich
    from app.ui.ansicht_auftraege import SPALTEN
    from core.dienste import auftraege
    pid, b, m, aid, vd = _fall(ws)
    _vorab_kern(pid, b, m, 1, vd)
    assert braucht_dich.stand(pid)["unterwegs"]["vorab"] == 1
    assert "1 vorab geliefert" in braucht_dich.unterwegs_zeile(braucht_dich.stand(pid)["unterwegs"])
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    fenster.zeige("auftraege")
    t = fenster.seiten["auftraege"]
    t.neu()
    i = [s_[1] for s_ in SPALTEN].index("bereitgestellt")                       # Gruppe in der Spalte „Bereitgestellt“
    sp = t.spaltenwidgets[i]
    from PySide6.QtWidgets import QLabel
    assert sp.zahl.text() == "1" and sp.findChild(QLabel, "gruppe_vorab").text() == "🔄 Vorab geliefert – in Arbeit"
    karte = t._karten[aid]
    assert karte in sp.findChildren(type(karte))
    assert karte.findChild(QLabel, "karte_vorab").text() == "Spiel hat v1 (vorab)"
    assert karte.findChild(QLabel, "karte_vorab_arbeit").text() == "in Arbeit: wartet auf deine Wünsche"
    assert "Spiel hat v1 (vorab) · in Arbeit: wartet auf deine Wünsche" in karte.toolTip()
    auftraege.status_setzen(pid, aid, "vorab", "mehr Rost", vorab_wuensche=True)
    assert braucht_dich.stand(pid)["unterwegs"]["ki"] == 1
    # Projektbaum: Symbol und Text
    from app.ui.projektbaum import _Name
    fenster.baum.neu()
    texte = [w.text() for w in fenster.baum.findChildren(_Name)]
    assert any(x.startswith("🔄 vorab – in Arbeit") for x in texte)


def test_keine_privaten_pfade():
    from pathlib import Path
    text = Path(__file__).read_text(encoding="utf-8")
    assert all(f"/{x}/" not in text for x in ("home", "media"))
