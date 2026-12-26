"""AB1: „Passt so – abnehmen“ ist schnell, gibt sofort Rückmeldung, und die Erfolgsanzeige ist lesbar.

Gemessen an einem echten Projekt (~120 wartende Modelle, 48 Grundriss-Beilagen): Der Klick hielt die Oberfläche
~9 s an, danach noch einmal ~7 s. Ursache: Die (unsichtbare) Seite „Entscheiden“ baute nach jeder Entscheidung alle
Kacheln samt Prüflisten neu, und der Speicher der Grundriss-Prüfung hielt nur 16 Einträge (bei mehr Beilagen wurde
jedes Mal alles neu geprüft). Das Konfetti mit „Abgenommen!“ lag als Kind-Widget hinter der 3D-Ansicht.

Alle Daten hier sind synthetisch (Temp-Werkstatt aus conftest/test_gui).
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from tests.test_gui import _app, fenster, glb_wuerfel, png, warte, ws  # noqa: F401  (Fixtures)


# ---------------------------------------------------------------------------------------------- Speicher im Kern
def _beilage_version(tmp_path: Path, i: int) -> Path:
    vd = tmp_path / f"m{i}" / "versionen" / "v1"
    (vd / "beilagen").mkdir(parents=True)
    (vd / "modell.glb").write_bytes(b"glb" + bytes([i]))
    (vd / "beilagen" / "grundriss.json").write_text("{}\n")
    return vd


def test_grundriss_speicher_haelt_mehr_als_16_beilagen(tmp_path, monkeypatch):
    """Vorher: > 16 Beilagen -> der Speicher wurde geleert, jede Prüfliste prüfte alle Grundrisse neu (Sekunden)."""
    from core.dienste import grundriss
    grundriss._CACHE.clear()
    gerechnet = []
    monkeypatch.setattr(grundriss, "pruefen", lambda mp, gp: gerechnet.append(mp) or {"punkte": [{"punkt": "G", "ok": True, "text": ""}]})
    versionen = [_beilage_version(tmp_path, i) for i in range(40)]
    for _ in range(3):
        for vd in versionen:
            assert grundriss.pruefpunkte(vd) == [{"punkt": "G", "ok": True, "text": ""}]
    assert len(gerechnet) == 40                                   # je Beilage genau einmal
    (versionen[0] / "beilagen" / "grundriss.json").write_text('{"neu": 1}\n')
    grundriss.pruefpunkte(versionen[0])
    assert len(gerechnet) == 41                                   # geänderte Beilage wird neu geprüft


def test_grundriss_speicher_wirft_nur_den_aeltesten_raus(tmp_path, monkeypatch):
    from core.dienste import grundriss
    grundriss._CACHE.clear()
    monkeypatch.setattr(grundriss, "CACHE_MAX", 3)
    gerechnet = []
    monkeypatch.setattr(grundriss, "pruefen", lambda mp, gp: gerechnet.append(mp.parent.parent.parent.name) or {"punkte": []})
    vs = [_beilage_version(tmp_path, i) for i in range(4)]
    for vd in vs:
        grundriss.pruefpunkte(vd)
    assert len(grundriss._CACHE) == 3
    gerechnet.clear()
    for vd in vs[1:]:
        grundriss.pruefpunkte(vd)
    assert gerechnet == []                                        # die drei jüngsten sind noch da


def test_grundriss_ergebnis_liegt_auch_auf_der_platte(tmp_path, monkeypatch):
    """Nach einem Neustart (Speicher leer) wird nicht wieder alles geprüft; ändert sich der Prüfcode, schon."""
    from core.dienste import grundriss
    grundriss._CACHE.clear()
    gerechnet = []
    erg = {"ok": True, "punkte": [{"punkt": "Grundriss", "ok": True, "text": "passt"}], "geschosse": [{"h": [0.0, 2.5]}]}
    monkeypatch.setattr(grundriss, "pruefen", lambda mp, gp: gerechnet.append(mp) or erg)
    vd = _beilage_version(tmp_path, 1)
    assert grundriss.pruefpunkte(vd) == erg["punkte"]
    grundriss._CACHE.clear()                                      # wie nach einem Neustart
    assert grundriss.pruefpunkte(vd) == erg["punkte"] and grundriss._pruefen_version(vd) == erg
    assert len(gerechnet) == 1
    monkeypatch.setattr(grundriss, "_CODE_STAND", (1, 2))         # Prüfcode geändert
    grundriss._CACHE.clear()
    grundriss.pruefpunkte(vd)
    assert len(gerechnet) == 2
    kaputt = grundriss._platten_datei(next(iter(grundriss._CACHE)))
    kaputt.write_text("{kein json")                               # kaputte Datei: einfach neu prüfen
    grundriss._CACHE.clear()
    grundriss.pruefpunkte(vd)
    assert len(gerechnet) == 3
    grundriss._CACHE.clear()


def test_pruefsummen_speicher_raeumt_nicht_alles_weg(tmp_path, monkeypatch):
    """Vorher: ab 513 Dateien wurde der sha256-Speicher komplett geleert (ein Projekt hat schnell > 800)."""
    from core.dienste import _datei, versionsschutz
    assert versionsschutz.SHA_CACHE_MAX >= 4096
    versionsschutz._SHA_CACHE.clear()
    monkeypatch.setattr(versionsschutz, "SHA_CACHE_MAX", 5)
    gerechnet = []
    echt = _datei.sha256_datei
    monkeypatch.setattr(_datei, "sha256_datei", lambda p: gerechnet.append(p) or echt(p))
    dateien = []
    for i in range(6):
        p = tmp_path / f"d{i}.bin"
        p.write_bytes(bytes([i]) * 10)
        dateien.append(p)
    for p in dateien:
        versionsschutz._sha(p)
    assert len(gerechnet) == 6 and len(versionsschutz._SHA_CACHE) == 5
    for p in dateien[1:]:
        versionsschutz._sha(p)
    assert len(gerechnet) == 6                                    # nur die älteste fiel heraus
    versionsschutz._SHA_CACHE.clear()


# ---------------------------------------------------------------------------------------------- ZIP im Hintergrund
def test_bereitstellen_ohne_paket_und_aufraeumen_laesst_laufendes_zip_stehen(ws):
    from core.dienste import lieferung, pakete, projekte, versionen
    p = projekte.anlegen("Testprojekt", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Tests")
    m = projekte.modell_anlegen(p, b, "Kiste")
    n, vd = projekte.neue_version(p, b, m)
    glb_wuerfel(vd / "modell.glb")
    versionen.manifest_schreiben(vd, {"modell": m, "version": n, "quelle": "ki", "status": "abgenommen",
                                      "lizenz": {"art": "eigen", "hinweise": []}})
    lieferung.bereitstellen(p, b, m, n, paket=False)
    z = pakete.zip_pfad(p, m, n)
    assert not z.exists()                                         # das ZIP baut der Aufrufer (Oberfläche: Hintergrund)
    tmp = z.with_name(z.name + ".tmp")
    tmp.write_bytes(b"halb")
    pakete._IN_ARBEIT.add(str(tmp))
    try:
        assert pakete.aufraeumen(p) == [] and tmp.exists()       # wird gerade geschrieben: bleibt
    finally:
        pakete._IN_ARBEIT.discard(str(tmp))
    assert pakete.aufraeumen(p) == [tmp.name]
    assert pakete.nach_bereitstellen(p, m, n) == z and z.is_file()


# ---------------------------------------------------------------------------------------------- Abnehmen in der 3D-Ansicht
def _viele_wartende(anzahl: int):
    """Projekt mit ``anzahl`` wartenden Modellen, jedes mit Prüfsummen im Manifest und Grundriss-Beilage."""
    from core.dienste import _datei, projekte, versionen
    p = projekte.anlegen("Testprojekt", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Tests")
    for i in range(anzahl):
        m = projekte.modell_anlegen(p, b, f"Teil {i:02d}")
        n, vd = projekte.neue_version(p, b, m)
        glb_wuerfel(vd / "modell.glb")
        (vd / "vorschau").mkdir(exist_ok=True)
        png(vd / "vorschau" / "ansicht_0.png")
        (vd / "beilagen").mkdir(exist_ok=True)
        (vd / "beilagen" / "grundriss.json").write_text("{}\n")
        versionen.manifest_schreiben(vd, {
            "modell": m, "version": n, "quelle": "ki", "dreiecke": 12, "masse_m": [1, 1, 1], "materialien": [],
            "lizenz": {"art": "eigen", "hinweise": []}, "status": "abnahme",
            "dateien": {"modell.glb": _datei.sha256_datei(vd / "modell.glb"),
                        "vorschau/ansicht_0.png": _datei.sha256_datei(vd / "vorschau" / "ansicht_0.png"),
                        "beilagen/grundriss.json": _datei.sha256_datei(vd / "beilagen" / "grundriss.json")}})
    return p, b


N_VIELE = 30


def test_abnehmen_baut_nicht_alles_neu_und_bleibt_im_zeitbudget(fenster, ws, monkeypatch):
    """Nach „Passt so“ rechnet ``aktualisieren`` weder Prüfsummen noch Grundriss-Prüfungen aller Versionen neu;
    die unsichtbare Seite „Entscheiden“ merkt sich das nur und baut beim Zeigen neu."""
    from core.dienste import _datei, grundriss, pakete, versionsschutz
    from app.ui import entscheidung
    grundriss._CACHE.clear()
    versionsschutz._SHA_CACHE.clear()
    geprueft = []
    monkeypatch.setattr(grundriss, "pruefen", lambda mp, gp: geprueft.append(mp) or {"punkte": []})
    p, b = _viele_wartende(N_VIELE)
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    fenster.zeige("abnahme")                                    # einmal alles aufbauen (wärmt die Speicher)
    warte(sek=0.2)
    ab = fenster.seiten["abnahme"]
    assert len(ab._kacheln) == N_VIELE and len(geprueft) == N_VIELE
    o = entscheidung.wartende_versionen(k)
    k.waehle(o[0]["bereich"], o[0]["modell"], o[0]["version"])
    fenster.zeige("ansicht")
    warte(sek=0.2)
    s = fenster.seiten["ansicht"]

    sha = []
    echt = _datei.sha256_datei
    monkeypatch.setattr(_datei, "sha256_datei", lambda q: sha.append(Path(q)) or echt(q))
    geprueft.clear()
    neu_gebaut = []
    echt_neu = ab.neu
    monkeypatch.setattr(ab, "neu", lambda *a: neu_gebaut.append(1) or echt_neu(*a))
    t = time.perf_counter()
    s._abnehmen()
    dauer = time.perf_counter() - t

    lief = pakete.lieferung_pfad(p, o[0]["modell"], o[0]["version"])
    assert all(lief in q.parents for q in sha), sha              # nur die Dateien der neuen Lieferung, keine Version
    assert len(sha) < N_VIELE                                   # (Lieferung + ZIP-Beschreibung, nie je Version)
    assert geprueft == []                                       # keine Grundriss-Prüfung neu
    assert neu_gebaut == [] and ab._faul_veraltet               # Entscheiden: nur vorgemerkt
    assert dauer < 5.0, f"Abnehmen dauerte {dauer:.2f} s"        # großzügig (langsame Rechner); gemessen < 1 s
    assert k.modell == o[1]["modell"]                           # weiter zum nächsten
    assert warte(lambda: pakete.zip_pfad(p, o[0]["modell"], o[0]["version"]).is_file(), 5)   # ZIP im Hintergrund

    fenster.zeige("abnahme")                                    # beim Zeigen: neu gebaut, ohne neue Prüfungen
    warte(sek=0.2)
    assert neu_gebaut and not ab._faul_veraltet
    assert len(ab._kacheln) == N_VIELE - 1 and geprueft == []


def test_knopf_zeigt_sofort_dass_abgenommen_wird(fenster, ws, monkeypatch):
    from app import kern
    from tests.test_gui import _auswahl
    pid, b, m, n, vd = _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    vorher = s.b_ok.titel.text()
    gesehen = []
    echt = kern.rufe

    def rufe(name, *a, **kw):
        if name == "lieferung.bereitstellen":
            gesehen.append((s.b_ok.titel.text(), s.b_ok.isEnabled()))
        return echt(name, *a, **kw)
    monkeypatch.setattr(kern, "rufe", rufe)
    s._abnehmen()
    assert gesehen == [("⏳  wird abgenommen …", False)]          # während der Arbeit
    assert s.b_ok.titel.text() == vorher                        # danach wie vorher


def test_knopf_bleibt_bei_nein_auf_die_rueckfrage(fenster, ws, monkeypatch):
    from app.ui import entscheidung
    from core.dienste import versionen
    from tests.test_gui import _auswahl
    pid, b, m, n, vd = _auswahl(fenster, ws)
    versionen.markierung_hinzu(vd, "Griff dünner", [0, 1, 0])
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.neu()
    texte = []
    monkeypatch.setattr(s, "_bestaetigen", lambda *a, **kw: texte.append(s.b_ok.titel.text()) or False)
    vorher = s.b_ok.titel.text()
    s._abnehmen()
    assert texte == [vorher] and s.b_ok.titel.text() == vorher and s.b_ok.isEnabled()
    assert versionen.manifest_lesen(vd)["status"] == "abnahme"
    assert entscheidung is not None


# ---------------------------------------------------------------------------------------------- Lesbare Erfolgsanzeige
def test_konfetti_liegt_als_eigenes_fenster_ueber_der_3d_ansicht(fenster, ws):
    """Das Konfetti ist ein eigenes durchsichtiges Fenster genau über dem Hauptfenster-Inhalt (für Klicks durchlässig) –
    so kann die 3D-Ansicht (WebEngine, eigene GPU-Fläche) es nicht mehr verdecken. Das Schild ist dunkel hinterlegt."""
    from PySide6.QtCore import QPoint, Qt
    from tests.test_gui import _auswahl
    _auswahl(fenster, ws)
    fenster.zeige("ansicht")
    warte(sek=0.2)
    s = fenster.seiten["ansicht"]
    from app.ui.ansicht_3d import ABGENOMMEN_TEXT, _feiern
    _feiern(s, s.b_ok)
    kf = fenster.konfetti
    assert kf.isWindow() and kf.isVisible()
    assert kf.windowFlags() & Qt.WindowTransparentForInput and kf.testAttribute(Qt.WA_TranslucentBackground)
    assert kf.testAttribute(Qt.WA_ShowWithoutActivating) and kf.testAttribute(Qt.WA_TransparentForMouseEvents)
    c = fenster.centralWidget()
    assert kf.geometry().topLeft() == c.mapToGlobal(QPoint(0, 0)) and kf.size() == c.size()
    assert kf.text == ABGENOMMEN_TEXT == "✓ Abgenommen – Paket liegt bereit"

    r = kf.schild_rechteck()
    assert kf.rect().contains(r.toRect())                       # ganz im Fenster
    assert r.width() > kf._schrift_metrik().horizontalAdvance(kf.text)   # der ganze Text passt aufs Schild
    img = kf.grab().toImage()
    probe = img.pixelColor(int(r.left() + 12), int(r.center().y()))       # Schild-Rand innen: dunkel hinterlegt
    assert probe.lightness() < 80 and probe.alpha() > 200
    assert kf.text_deckkraft(0.0) == 1.0 and kf.text_deckkraft(0.6) == 1.0 and kf.text_deckkraft(1.0) == 0.0
    assert warte(lambda: not kf.isVisible(), kf.DAUER + 2)      # verschwindet von selbst


def test_konfetti_ohne_fensterunterstuetzung_als_kind(monkeypatch):
    """Auf Plattformen, die freie durchsichtige Fenster nicht sicher können (z. B. Wayland), bleibt es ein Kind-Widget."""
    from PySide6.QtWidgets import QWidget
    from app.ui import ueberlagerung
    monkeypatch.setattr(ueberlagerung, "_als_fenster", lambda: False)
    w = QWidget()
    w.resize(400, 300)
    kf = ueberlagerung.Konfetti(w)
    assert not kf.isWindow() and kf.parentWidget() is w
    kf.feuern(None, "✓ Abgenommen – Paket liegt bereit")
    assert kf.geometry() == w.rect()
    kf._timer.stop()
    w.deleteLater()


@pytest.mark.parametrize("seite", ["ansicht", "abnahme"])
def test_feiern_kommt_nach_der_arbeit(fenster, ws, monkeypatch, seite):
    """Erst die Arbeit (auch der Wechsel zum nächsten Modell), dann das Konfetti – sonst steht die Animation."""
    from tests.test_gui import _auswahl
    import app.ui.ansicht_3d as a3d
    pid, b, m, n, vd = _auswahl(fenster, ws)
    reihenfolge = []
    monkeypatch.setattr(a3d, "_feiern", lambda *a, **kw: reihenfolge.append("feiern"))
    fenster.zeige(seite)
    warte(sek=0.2)
    s = fenster.seiten[seite]
    echt = s._nach_entscheidung
    monkeypatch.setattr(s, "_nach_entscheidung", lambda *a: (reihenfolge.append("weiter"), echt(*a)))
    if seite == "ansicht":
        s._abnehmen()
    else:
        s.waehle(b, m)
        s._nehmen()
    assert reihenfolge == ["weiter", "feiern"]
