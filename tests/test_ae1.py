"""AE1: Änderungsbericht „📝 Was ist neu in vN“ – Ablage (aenderungen.json über versionsschutz.nachtrag), Vorbelegung der
Wünsche der Vorversion (Markierungen, Chat), Prüfpunkt „Änderungsbericht“, MCP-Werkzeug ``aenderungen_ablegen``, Anzeige
in 3D und „Entscheiden“, Link in der Chat-Statuszeile; dazu der Absender auf der Auftragstafel.
Offscreen, nur synthetische Daten."""

from __future__ import annotations

import json
import os
import stat

import pytest
from PySide6.QtGui import QColor, QImage

from tests.test_gui import _auswahl, fenster, glb_wuerfel, modell_mit_version, png, warte, ws  # noqa: F401


def _bild(pfad, farbe="#30a060"):
    img = QImage(80, 60, QImage.Format_RGB32)
    img.fill(QColor(farbe))
    assert img.save(str(pfad))
    return pfad


def _zweite_version(pid, b, m, status="abnahme"):
    from core.dienste import projekte, versionen
    n, vd = projekte.neue_version(pid, b, m)
    glb_wuerfel(vd / "modell.glb")
    (vd / "vorschau").mkdir(exist_ok=True)
    png(vd / "vorschau" / "ansicht_0.png")
    versionen.manifest_schreiben(vd, {"modell": m, "version": n, "quelle": "skript", "erstellt": "2026-01-01T10:00:00+01:00",
                                      "dreiecke": 12, "masse_m": [1, 1, 1], "lizenz": {"art": "eigen", "hinweise": []},
                                      "status": status})
    return n, vd


def _mit_wuenschen(ws, tmp_path):
    """v1 mit zwei Markierungen (eine mit Stelle + Vorbild) und einem Chat-Wunsch ohne Markierung; v2 neu gebaut."""
    from core.dienste import chat, versionen
    pid, b, m, n1, vd1 = modell_mit_version(ws)
    versionen.markierung_hinzu(vd1, "Griff dunkler", [0.1, 0.5, 0.2], {"pos": [2, 1, 2], "ziel": [0, 0.5, 0]},
                               vorbilder=[_bild(tmp_path / "muster.png")])
    versionen.markierung_hinzu(vd1, "Insgesamt etwas kleiner", None)
    cm = chat.schreiben(pid, "timo", "Bitte auch die Klinge glänzender", name="Timo",
                        bezug={"bereich": b, "modell": m, "version": n1}, art="wunsch")
    n2, vd2 = _zweite_version(pid, b, m)
    return pid, b, m, vd1, vd2, cm


# ---------------------------------------------------------------- Kern
def test_vorbelegung_und_pruefpunkt(ws, tmp_path):
    from core.dienste import aenderungen, versionen
    pid, b, m, vd1, vd2, cm = _mit_wuenschen(ws, tmp_path)
    assert aenderungen.quell_version(vd2) == 1 and aenderungen.quell_version(vd1) is None
    vor = aenderungen.wuensche_vorbelegen(vd2)
    assert [w["wunsch_id"] for w in vor] == ["m1", "m2", cm["id"]]
    assert vor[1].get("allgemein") and vor[2]["quelle"] == "chat"
    # ohne Bericht: Prüfpunkt „fehlt“ (neueste Version), v1 hat keine Vorversion → kein Punkt
    p = aenderungen.pruefpunkt(vd2)
    assert p["ok"] is False and "fehlt" in p["text"] and "3 Wünsche zu v1" in p["text"]
    assert aenderungen.pruefpunkt(vd1) is None
    assert any(x["punkt"] == "Änderungsbericht" and x["ok"] is False for x in versionen.pruefliste(pid, None, vd2))


def test_ablegen_status_und_nachtrag(ws, tmp_path):
    from core.dienste import aenderungen, versionen
    pid, b, m, vd1, vd2, cm = _mit_wuenschen(ws, tmp_path)
    erg = aenderungen.ablegen(vd2, "Griff ist jetzt dunkel.", [
        {"markierung": 1, "status": "Umgesetzt", "umsetzung": "Der Griff hat jetzt ein dunkles Holz.",
         "bild": str(_bild(tmp_path / "vorher_nachher.png", "#202020"))},
        {"wunsch_id": "m2", "status": "nicht umgesetzt", "umsetzung": "Die Größe steht im Auftrag fest; bitte bestätigen."},
    ], sonstiges="Kanten etwas runder", offen=["Klinge folgt"], wer="test")
    assert erg["fehlt"] == [cm["id"]]
    assert any("ohne Status" in h for h in erg["hinweise"])
    b_ = aenderungen.lesen(vd2)
    assert [w["status"] for w in b_["wuensche"]] == ["umgesetzt", "nicht_umgesetzt", None]
    assert b_["quell_version"] == 1 and b_["sonstiges"] == ["Kanten etwas runder"] and b_["offen"] == ["Klinge folgt"]
    assert (vd2 / b_["wuensche"][0]["bild"]).is_file()
    assert any(n["datei"] == "aenderungen.json" for n in versionen.manifest_lesen(vd2).get("nachtraege", []))
    assert aenderungen.pruefpunkt(vd2)["ok"] is False
    # vollständig: jeder Wunsch mit Status → ✓; Fachbegriffe ergeben nur einen Hinweis
    erg = aenderungen.ablegen(vd2, "Griff dunkel, Klinge glänzt.", [
        {"wunsch_id": "m1", "status": "umgesetzt", "umsetzung": "dunkles Holz"},
        {"wunsch_id": "m2", "status": "Rückfrage", "umsetzung": "Wie viel kleiner?"},
        {"wunsch_id": cm["id"], "status": "teilweise", "umsetzung": "Klinge_Mesh in modell.glb bytegleich"}])
    assert erg["fehlt"] == [] and any("Fachbegriffe" in h for h in erg["hinweise"])
    p = aenderungen.pruefpunkt(vd2)
    assert p["ok"] is True and "1 umgesetzt" in p["text"] and "1 teilweise" in p["text"] and "1 Rückfrage" in p["text"]
    assert aenderungen.status_normal("Nicht umgesetzt") == "nicht_umgesetzt" and aenderungen.status_normal("quatsch") is None
    with pytest.raises(ValueError):
        aenderungen.ablegen(vd2, "  ")


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignoriert chmod a-w")
def test_geschuetzt_und_abgenommen(ws, tmp_path):
    from core.dienste import aenderungen, versionen, versionsschutz
    pid, b, m, vd1, vd2, cm = _mit_wuenschen(ws, tmp_path)
    assert not (vd2 / "modell.glb").stat().st_mode & stat.S_IWUSR          # abgelegt und geschützt
    aenderungen.ablegen(vd2, "neu", [])
    assert not versionsschutz.ist_datendatei(vd2, vd2 / "aenderungen.json")
    assert versionsschutz.pruefen(vd2) == []
    versionen.manifest_aendern(vd2, status="abgenommen")
    with pytest.raises(versionsschutz.VersionGeschuetzt):
        aenderungen.ablegen(vd2, "später")


def test_aeltere_version_ohne_bericht_nur_hinweis(ws, tmp_path):
    from core.dienste import aenderungen
    pid, b, m, vd1, vd2, cm = _mit_wuenschen(ws, tmp_path)
    _zweite_version(pid, b, m)                                          # v3: v2 ist nicht mehr die neueste
    p = aenderungen.pruefpunkt(vd2)
    assert p["ok"] is None and "kein Änderungsbericht" in p["text"]


def test_mcp_werkzeug(ws, tmp_path):
    import mcp_server
    pid, b, m, vd1, vd2, cm = _mit_wuenschen(ws, tmp_path)

    def rufe(**args):
        r = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": "aenderungen_ablegen", "arguments": args}})["result"]
        assert not r.get("isError"), r
        return json.loads(r["content"][0]["text"])

    v = rufe(projekt=pid, bereich=b, modell=m)
    assert v["version"] == 2 and v["quell_version"] == 1 and [w["wunsch_id"] for w in v["wuensche"]][:2] == ["m1", "m2"]
    assert v["bericht"] is None
    e = rufe(projekt=pid, bereich=b, modell=m, kurz="Griff dunkler.", wuensche=[
        {"wunsch_id": w["wunsch_id"], "status": "umgesetzt", "umsetzung": "erledigt wie gewünscht"} for w in v["wuensche"]])
    assert e["fehlt"] == [] and e["bericht"]["kurz"] == "Griff dunkler."
    bew = mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "version_bewerten", "arguments": {"projekt": pid, "bereich": b, "modell": m}}})["result"]
    pl = json.loads(bew["content"][0]["text"])["pruefliste"]
    assert next(p for p in pl if p["punkt"] == "Änderungsbericht")["ok"] is True


# ---------------------------------------------------------------- Anzeige
def test_bericht_daten_mit_marken_und_technik(ws, tmp_path):
    from app.ui import aenderungsbericht as ae
    from core.dienste import aenderungen, chat
    pid, b, m, vd1, vd2, cm = _mit_wuenschen(ws, tmp_path)
    (vd2 / "bericht.md").write_text("# Technik\nKnoten X bytegleich", encoding="utf-8")
    chat.schreiben(pid, "system", f"🔍 v2 liegt zur Abnahme – Axt\nv2 · alte Notiz der KI", bezug={"bereich": b, "modell": m,
                   "version": 2}, art="status", status="abnahme")
    d = ae.bericht_daten(vd2, pid)                                      # ohne Bericht: Wünsche + bisherige Notiz
    assert d["bericht"] is None and "alte Notiz" in d["verlauf"] and len(d["wuensche"]) == 3
    assert all(w["status"] is None for w in d["wuensche"])
    aenderungen.ablegen(vd2, "Neu: Griff.", [{"wunsch_id": "m1", "status": "umgesetzt", "umsetzung": "dunkel"}])
    d = ae.bericht_daten(vd2, pid)
    w1 = d["wuensche"][0]
    assert w1["kamera"]["pos"] == [2, 1, 2] and w1["punkt"] and len(w1["vorbilder"]) == 1 and w1["vorbilder"][0].is_file()
    assert d["wuensche"][1].get("allgemein") and d["verlauf"] == "" and "bytegleich" in d["technik"]
    assert ae.zahlen_text(d["wuensche"]) == "✓ 1 umgesetzt · · 2 keine Angabe"


def test_3d_schublade_was_ist_neu(fenster, ws, tmp_path):
    from core.dienste import aenderungen
    pid, b, m, vd1, vd2, cm = _mit_wuenschen(ws, tmp_path)
    (vd2 / "bericht.md").write_text("Technik", encoding="utf-8")
    aenderungen.ablegen(vd2, "Der Griff ist dunkel.", [{"wunsch_id": "m1", "status": "umgesetzt", "umsetzung": "dunkles Holz"},
                                                       {"wunsch_id": "m2", "status": "teilweise", "umsetzung": "etwas"}])
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    k.waehle(b, m, 2)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.3)
    assert s.b_was_neu.isVisibleTo(s) and s.b_was_neu.text().startswith("📝 Was ist neu in v2")
    s.aenderungen_zeigen()
    assert warte(lambda: s.schublade.ist_offen("neu"), 3)
    assert [z.w["status"] for z in s.was_neu.zeilen] == ["umgesetzt", "teilweise", None]
    assert s.was_neu.technik is not None and not s.was_neu.technik.ist_offen()   # Technik eingeklappt
    s.was_neu.zeilen[0].gewaehlt.emit(s.was_neu.zeilen[0].w)
    assert "Nr. 1" in s.meldung.text() or "Nr. 1" in getattr(s, "_letzte_meldung", s.meldung.text())
    k.waehle(b, m, 1)                                                     # v1 hat keine Vorversion: kein Knopf
    warte(sek=0.2)
    assert not s.b_was_neu.isVisibleTo(s)


def test_entscheiden_knopf_und_dialog(fenster, ws, tmp_path):
    from core.dienste import aenderungen
    pid, b, m, vd1, vd2, cm = _mit_wuenschen(ws, tmp_path)
    aenderungen.ablegen(vd2, "Griff dunkel.", [{"wunsch_id": "m1", "status": "umgesetzt", "umsetzung": "dunkel"}])
    k = fenster.kontext
    k.setze_projekt(pid)
    k.aktualisieren()
    fenster.zeige("abnahme")
    ab = fenster.seiten["abnahme"]
    ab.neu()
    ab.waehle(b, m)
    warte(sek=0.3)
    kn = ab.vorschau.b_was_neu
    assert kn.isVisibleTo(ab.vorschau) and "v2" in kn.text() and "✓ 1 umgesetzt" in kn.text()
    ab._was_neu_oeffnen()
    dlg = ab._was_neu_dialog
    assert [z.w["wunsch_id"] for z in dlg.bericht.zeilen][:2] == ["m1", "m2"]
    dlg.bericht.zeilen[0].gewaehlt.emit(dlg.bericht.zeilen[0].w)        # Klick: in 3D öffnen, Schublade „Was ist neu“
    assert warte(lambda: fenster.aktuelle_ansicht() == "ansicht", 3)
    assert warte(lambda: fenster.seiten["ansicht"].schublade.ist_offen("neu"), 3)


def test_chat_statuszeile_verlinkt(ws):
    from app.ui.chat import NachrichtBlase
    from PySide6.QtWidgets import QPushButton
    m = {"id": "x1", "nr": 1, "von": "system", "text": "🔍 v2 liegt zur Abnahme – Axt", "art": "status", "status": "abnahme",
         "bezug": {"projekt": "p", "bereich": "b", "modell": "axt", "version": 2}, "zeit": "2026-01-01T10:00:00+01:00"}
    bl = NachrichtBlase(m, "p", False, False)
    kn = [k for k in bl.findChildren(QPushButton) if "Was ist neu" in k.text()]
    assert len(kn) == 1
    got = []
    bl.schild_geklickt.connect(got.append)
    kn[0].click()
    assert got and got[0]["zeige"] == "aenderungen" and got[0]["version"] == 2
    andere = NachrichtBlase(dict(m, status="eingang"), "p", False, False)
    assert not [k for k in andere.findChildren(QPushButton) if "Was ist neu" in k.text()]


# ---------------------------------------------------------------- Auftragstafel: Absender lesbar
def test_absender_eigene_zeile(fenster, ws):
    from app.ui.ansicht_auftraege import absender_text
    from core.dienste import auftraege, projekte
    from PySide6.QtWidgets import QLabel
    assert absender_text("timo") == "von Timo"
    assert absender_text("Demo-Sitzung (Paket A, auf Wunsch)") == "von Demo-Sitzung · Paket A, auf Wunsch"
    p = projekte.anlegen("Testprojekt", "godot")["id"]
    a = auftraege.anlegen(p, {"titel": "Demo", "absender": "Demo-Sitzung (Paket A, auf Wunsch, mit langem Zusatz zum Kürzen)"})
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    fenster.zeige("auftraege")
    av = fenster.seiten["auftraege"]
    assert warte(lambda: a["id"] in av._karten, 3)
    karte = av._karten[a["id"]]
    l_ = karte.findChild(QLabel, "karte_absender")
    assert l_ is not None and l_.text().startswith("von Demo-Sitzung")
    assert "Absender: Demo-Sitzung" in karte.toolTip()
    assert karte.minimumSizeHint().width() <= karte.width() + 1
