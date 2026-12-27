"""PU1: Werkstatt-Chat in der Oberfläche (Seite „Chat“, Chat-Leiste rechts, Nachbessern → Chat) und ⚙ Einstellungen
mit der KI-Verbindung. Offscreen, nur neutrale Demodaten."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from tests.test_gui import _auswahl, _klick, _mit_quellbild, _zweites_modell, fenster, png, warte, ws  # noqa: F401


def _chat():
    from core.dienste import chat
    return chat


# ---------------------------------------------------------------- Navigation und Zähler
def test_navigation_chat_ohne_spaeter_und_einstellungen(fenster):
    assert fenster.nav["chat"].titel == "Chat" and not fenster.nav["chat"].spaeter
    assert "einstellungen" in fenster.nav and "einstellungen" in fenster.seiten
    fenster.zeige("einstellungen")
    assert fenster.aktuelle_ansicht() == "einstellungen"
    titel = [b["titel"] for b in fenster._befehle() if b["art"] == "Seite"]
    assert "Chat" in titel and any(t.startswith("Einstel") for t in titel)


def test_ungelesen_zaehler_und_lesen(fenster, ws):
    chat = _chat()
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("auftraege")
    chat.schreiben(pid, "ki", "Fertig, schau mal", name="Modellbau-KI", bezug={"bereich": b, "modell": m, "version": n})
    chat.schreiben(None, "spiel", "Allgemeine Frage")
    fenster.chat_pruefen()
    assert fenster.nav["chat"].zahl == 2                                 # Projekt + allgemein
    fenster.zeige("chat")
    warte(sek=0.3)
    assert fenster.nav["chat"].zahl == 1                                 # Projekt-Chat gesehen, allgemein noch offen
    s = fenster.seiten["chat"]
    texte = [bl.m["text"] for bl in s.panel.verlauf.blasen]
    assert "Fertig, schau mal" in texte
    s.quelle.setCurrentIndex(s.quelle.findData(""))
    s._quelle_gewaehlt()
    warte(sek=0.3)
    fenster.chat_pruefen()
    assert fenster.nav["chat"].zahl == 0


# ---------------------------------------------------------------- Chat-Seite
def test_senden_antworten_filter_und_schild(fenster, ws):
    chat = _chat()
    pid, b, m, n, vd = _auswahl(fenster, ws)
    q = chat.schreiben(pid, "ki", "Soll der Griff aus Holz sein?", name="Modellbau-KI", frage=True,
                       bezug={"bereich": b, "modell": m, "version": n})
    chat.schreiben(pid, "system", "anderes Modell", bezug={"bereich": b, "modell": "anders"})
    fenster.zeige("chat")
    s = fenster.seiten["chat"]
    warte(sek=0.2)
    # Filter: offene Fragen an mich
    s.zeige_offen()
    assert [bl.m["id"] for bl in s.panel.verlauf.blasen] == [q["id"]]
    # Antworten-Knopf an der KI-Nachricht → Antwort verweist darauf
    blase = s.panel.verlauf.blasen[0]
    blase.findChild(type(s.panel.eingabe.b_senden), "chat_antworten").click()
    assert s.panel.eingabe.antwort_zeile.isVisibleTo(s)
    s.panel.eingabe.feld.setPlainText("Ja, dunkles Holz")
    QTest.keyClick(s.panel.eingabe.feld, Qt.Key_Return, Qt.ControlModifier)      # Strg+Enter sendet
    warte(sek=0.2)
    letzte = chat.lesen(pid)[-1]
    assert letzte["von"] == "timo" and letzte["text"] == "Ja, dunkles Holz" and letzte["antwort_auf"] == [q["id"]]
    assert letzte["bezug"]["modell"] == m and s.panel.eingabe.feld.toPlainText() == ""
    assert chat.offen(pid)["fragen_an_timo"] == []
    # Modellfilter
    s.zeige_modell(b, "anders")
    assert [bl.m["text"] for bl in s.panel.verlauf.blasen] == ["anderes Modell"]
    # Schild „Modell vN“ öffnet die 3D-Ansicht
    s.zeige_modell(b, m)
    schild = s.panel.verlauf.blasen[0].findChild(type(s.panel.eingabe.b_senden), "chat_schild")
    assert schild.text() == f"🧊 {m} v{n}"
    fenster.kontext.waehle("", "", None)
    schild.click()
    assert fenster.aktuelle_ansicht() == "ansicht" and fenster.kontext.modell == m and fenster.kontext.version == n


def test_bild_anhaengen_und_leere_nachricht(fenster, ws, tmp_path):
    chat = _chat()
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("chat")
    s = fenster.seiten["chat"]
    e = s.panel.eingabe
    e.b_senden.click()                                                   # leer: nichts passiert
    assert chat.lesen(pid) == [] or all(x["von"] != "timo" for x in chat.lesen(pid))
    e.bild_dazu([str(png(tmp_path / "skizze.png")), str(tmp_path / "text.txt")])
    assert len(e._bilder) == 1 and e.anhang_zeile.isVisibleTo(s)
    e.b_senden.click()
    warte(sek=0.2)
    letzte = chat.lesen(pid)[-1]
    assert letzte["von"] == "timo" and letzte["bilder"] and not e._bilder


# ---------------------------------------------------------------- Chat-Leiste
def test_leiste_nur_in_werkstatt_3d_entscheiden(fenster, ws):
    _auswahl(fenster, ws)
    for key, sichtbar in (("werkstatt", True), ("ansicht", True), ("abnahme", True), ("auftraege", False),
                          ("chat", False), ("einstellungen", False), ("projekt", False)):
        fenster.zeige(key)
        assert fenster.chat_leiste.isVisible() == sichtbar, key


def test_leiste_verdeckt_nichts_und_macht_fenster_nicht_breiter(fenster, ws):
    from app.hauptfenster import MIN_BREITE
    _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    fenster.resize(MIN_BREITE, 800)
    warte(sek=0.3)
    leiste, stapel = fenster.chat_leiste, fenster.stapel
    assert fenster.width() <= MIN_BREITE + 2
    assert leiste.geometry().left() >= stapel.geometry().right()          # neben der Seite, nicht darüber
    assert leiste.geometry().bottom() < fenster.fuss.geometry().top() + 1  # über der Fußzeile, nicht unten rechts darüber
    leiste.oeffnen(True)
    warte(sek=0.2)
    from app.ui.chat import LEISTE_BREITE      # UI13: schmaler (300 statt 360) plus Ziehgriff
    assert leiste.inhalt.width() == LEISTE_BREITE and leiste.geometry().left() >= stapel.geometry().right()
    leiste.oeffnen(False)


def test_nachbessern_ki_wuensche_im_chat_und_leiste(fenster, ws):
    """Jede Markierung und die freie Anmerkung werden eigene Timo-Nachrichten (mit Bild, Kategorie, Pose); die Leiste
    klappt auf und bleibt beim geschickten Modell, auch nach dem Sprung zum nächsten."""
    from app.ui import entscheidung
    from core.dienste import auftraege, versionen
    chat = _chat()
    pid, b, m, n, vd = _auswahl(fenster, ws)
    _zweites_modell(ws, pid, b)
    a = auftraege.anlegen(pid, {"titel": "Axt", "bereich": b, "modell": m})
    auftraege.status_setzen(pid, a["id"], "abnahme")
    m1 = versionen.markierung_hinzu(vd, "Klinge schärfer", [0, 1, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]}, arten=["form"],
                                    pose={"name": "Ausgeklappt", "art": "clip", "clip": "auf", "stelle": "ende"})
    versionen.markierung_hinzu(vd, "Insgesamt dunkler", None, arten=["oberflaeche"])
    (vd / entscheidung.WUNSCHBILDER).mkdir()
    png(vd / entscheidung.WUNSCHBILDER / f"m{m1['nr']}.png", "#3080c0")    # Aufnahme beim Markieren
    fenster.kontext.aktualisieren()
    fenster.kontext.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.3)
    s.anmerkung.setPlainText("Stiel etwas länger")
    s.anmerkung_arten.setze(["form"])
    assert not fenster.chat_leiste.ist_offen()
    s._ki_beauftragen()
    warte(sek=0.4)
    ms = chat.lesen(pid)
    wuensche = [x for x in ms if x.get("art") == "wunsch"]
    assert [x["text"] for x in wuensche] == ["Klinge schärfer", "(allgemein, fürs ganze Modell) Insgesamt dunkler",
                                             "Stiel etwas länger"]
    assert all(x["von"] == "timo" and x["braucht_antwort"] and x["bezug"]["auftrag"] == a["id"] for x in wuensche)
    assert wuensche[0]["arten"] == ["form"] and wuensche[0]["pose"]["name"] == "Ausgeklappt"
    assert wuensche[0]["bezug"]["markierung"] == m1["nr"] and wuensche[0]["bezug"]["version"] == n
    assert wuensche[1]["arten"] == ["oberflaeche"] and wuensche[2]["arten"] == ["form"]
    assert all(x.get("bilder") for x in wuensche)                        # Stelle bzw. Vorschau als Bild
    assert ms[-1]["von"] == "system" and ms[-1]["text"].startswith("↩ Zurück an die KI")
    assert len(chat.offen(pid)["an_ki"]) == 3
    # Leiste: aufgeklappt, angeheftet auf das geschickte Modell, obwohl die Ansicht weitergesprungen ist
    leiste = fenster.chat_leiste
    assert fenster.kontext.modell != m
    assert leiste.ist_offen() and leiste._angeheftet[:2] == (b, m) and leiste.b_folgen.isVisibleTo(leiste)
    texte = [bl.m["text"] for bl in leiste.panel.verlauf.blasen]
    assert "Klinge schärfer" in texte and "Stiel etwas länger" in texte
    # später antwortet die KI – sie erscheint in der Leiste
    chat.schreiben(pid, "ki", "Klinge ist schärfer, v2 kommt", name="Modellbau-KI", antwort_auf=[wuensche[0]["id"]],
                   bezug={"bereich": b, "modell": m})
    fenster.chat_pruefen()
    warte(sek=0.2)
    assert "Klinge ist schärfer, v2 kommt" in [bl.m["text"] for bl in leiste.panel.verlauf.blasen]
    # „Auswahl folgen“ → wieder das gezeigte Modell
    leiste.b_folgen.click()
    assert leiste._angeheftet is None and leiste.panel.ziel[1] == fenster.kontext.modell


def test_nachbessern_neu_kneten_ohne_ki(fenster, ws, monkeypatch):
    from app.ui import entscheidung
    chat = _chat()
    pid, b, m, n, vd = _auswahl(fenster, ws)
    _mit_quellbild(fenster, b, m)
    monkeypatch.setattr(fenster.kontext.warteschlange, "einreihen", lambda art, daten: "job-x")
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    warte(sek=0.2)
    s.anmerkung.setPlainText("Klinge länger")
    s._neu_kneten()
    warte(sek=0.3)
    ms = chat.lesen(pid)
    w = [x for x in ms if x.get("art") == "wunsch"]
    assert [x["text"] for x in w] == ["Klinge länger"] and "braucht_antwort" not in w[0]
    assert "wird neu geknetet" in ms[-1]["text"] and chat.offen(pid)["an_ki"] == []
    assert entscheidung._gepostet


def test_wunschbild_beim_markieren(fenster, ws):
    """Beim Speichern eines Wunsches nimmt die 3D-Ansicht den Blick auf die Stelle auf (wunschbilder/m<nr>.png)."""
    from app.ui import entscheidung
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    aufgenommen = []
    s.ansicht.bild_speichern = lambda ziel, fertig=None: aufgenommen.append(ziel) or True
    s._neu_punkt = ([0, 1, 0], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    s.neu_text.setText("Hier eine Kerbe")
    s._marke_anlegen()
    assert aufgenommen == [vd / entscheidung.WUNSCHBILDER / "m1.png"] and aufgenommen[0].parent.is_dir()


# ---------------------------------------------------------------- Einstellungen
def test_einstellungen_ki_verbindung(fenster, ws, tmp_path):
    from app import merker
    from core.dienste import ki_verbindung
    fenster.zeige("einstellungen")
    e = fenster.seiten["einstellungen"]
    assert e.status_neu()["text"].startswith("⚪ keine KI verbunden")
    ki_verbindung.melden(name="Claude Code (Modellbau)", art="claude-code", modellbau=True)
    st = e.status_neu()
    assert e.status.text().startswith("🟢 Claude Code (Modellbau) verbunden – zuletzt aktiv vor")
    fenster.chat_pruefen()
    assert "Claude Code (Modellbau)" in fenster.pille_mcp._text.text() and st["verbunden"]
    # Kopier-Knöpfe
    from PySide6.QtWidgets import QPushButton
    e.findChild(QPushButton, "kopieren_claude").click()
    assert QGuiApplication.clipboard().text().startswith("claude mcp add --scope user knetomati --env KNETOMATI_WERKSTATT=")
    assert "mcp_server.py" in QGuiApplication.clipboard().text()
    e.findChild(QPushButton, "kopieren_codex_toml").click()
    assert QGuiApplication.clipboard().text().startswith("[mcp_servers.knetomati]")
    # Startauftrag: fehlt → Beispiel mit Hinweis; eigene Datei → deren Text
    merker.setze("startauftrag_pfad", str(tmp_path / "fehlt.md"))
    sa = e.startauftrag_laden()
    assert not sa["da"] and e.sa_hinweis.isVisibleTo(e) and "ki_anmelden" in e.sa_text.toPlainText()
    (tmp_path / "start.md").write_text("Startauftrag für die Demo", encoding="utf-8")
    merker.setze("startauftrag_pfad", str(tmp_path / "start.md"))
    e.startauftrag_laden()
    assert e.sa_text.toPlainText() == "Startauftrag für die Demo" and not e.sa_hinweis.isVisibleTo(e)
    e.findChild(QPushButton, "kopieren_startauftrag").click()
    assert QGuiApplication.clipboard().text() == "Startauftrag für die Demo"
    assert not e.findChild(QPushButton, "session_starten").isEnabled()     # kommt später
    merker.setze("startauftrag_pfad", "")
    ki_verbindung.abmelden()


def test_uebernahme_beim_start(ws):
    """Beim ersten Start übernimmt die App den alten Auftragsverlauf in den Chat (einmal)."""
    import json
    from app.hauptfenster import Hauptfenster
    from core.dienste import auftraege, projekte
    from tests.test_gui import FakeWarteschlange
    chat = _chat()
    pid = projekte.anlegen("Alt", "godot")["id"]
    a = auftraege.anlegen(pid, {"titel": "Altes Ding"})
    o = auftraege.ordner(pid, a["id"]) / "auftrag.json"
    j = json.loads(o.read_text(encoding="utf-8"))
    j["verlauf"] = [{"zeit": "2026-10-01T10:00:00+02:00", "status": "zurueck", "notiz": "Dach flacher"}]
    o.write_text(json.dumps(j), encoding="utf-8")
    chat.pfad(pid).unlink()
    (chat.chat_dir(pid) / chat.UEBERNAHME_DATEI).unlink(missing_ok=True)
    f = Hauptfenster(warteschlange_fabrik=FakeWarteschlange, autostart=False)
    try:
        texte = [m["text"] for m in chat.lesen(pid)]
        assert texte[0] == "Dach flacher" and texte[1].startswith("📥 Neuer Auftrag")     # nach Zeit sortiert
        assert not chat.uebernahme_noetig(pid)
    finally:
        f.close()
        f.deleteLater()
        warte(sek=0.2)


def test_enter_sendet_umschalt_enter_neue_zeile(fenster):
    """Timo 27.12.: Im Chat sendet Enter, Umschalt+Enter macht eine neue Zeile."""
    from PySide6.QtTest import QTest
    from app.ui.chat import ChatEingabe
    e = ChatEingabe()
    gesendet = []
    e.senden.connect(lambda t, b: gesendet.append(t))
    e.feld.setPlainText("erste")
    e.feld.moveCursor(e.feld.textCursor().MoveOperation.End)
    QTest.keyClick(e.feld, Qt.Key_Return, Qt.ShiftModifier)
    assert not gesendet and "\n" in e.feld.toPlainText()
    QTest.keyClick(e.feld, Qt.Key_Return)
    assert gesendet and gesendet[-1].startswith("erste")
