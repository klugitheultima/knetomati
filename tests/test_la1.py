"""LA1: Layout der 3D-Welt – nichts überlappt, das Fenster passt auf 1080p/1440p bei 125 %, der Zustandsknopf zeigt die
gerade sichtbare Clip-Pose, die Kopfleiste blendet in Stufen sauber aus. Nur Geometrie (keine Pixel), neutrale Demodaten."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRect, Signal

from tests.test_cl1 import figur_viele_clips
from tests.test_gui import fenster, glb_wuerfel, png, warte, ws  # noqa: F401

# 1080p bzw. 1440p mit 125 % Zoom (QT_SCALE_FACTOR): so viel Platz bleibt in logischen Pixeln (ohne Taskleiste/Titel)
P1080_125 = (1536, 800)
P1440_125 = (2048, 1090)
MIN_HOEHE_ZIEL = 780


# ---------------------------------------------------------------------------------------------- Hilfen
def _figur_mit_wuenschen(fenster, ws, runde=True):
    """Figur mit 8 Clips in v1 und v2, Wünsche in beiden Versionen (→ Prüfliste), laufende Bewertungsrunde."""
    from core.dienste import auftraege, projekte, runden, versionen
    p = projekte.anlegen("Demo", "godot")["id"]
    b = projekte.bereich_anlegen(p, "Figuren")
    m = projekte.modell_anlegen(p, b, "Laeufer")
    a = auftraege.anlegen(p, {"titel": "Demo – Läufer mit vielen Bewegungen", "bereich": b, "modell": m, "weg": "ki"})
    for v in (1, 2):
        n, vd = projekte.neue_version(p, b, m)
        figur_viele_clips(vd / "modell.glb")
        (vd / "vorschau").mkdir(exist_ok=True)
        png(vd / "vorschau" / "ansicht_0.png")
        versionen.manifest_schreiben(vd, {"modell": m, "version": n, "quelle": "ki", "dreiecke": 40, "masse_m": [0.4, 2, 0.4],
                                          "materialien": [], "parameter": {}, "lizenz": {"art": "eigen", "hinweise": []},
                                          "status": "abnahme", "auftrag": a["id"]})
        for i in range(3 if v == 1 else 4):
            versionen.markierung_hinzu(vd, f"Wunsch {i + 1} zu v{v}: Jacke knickt beim Gehen an der Hüfte ein", punkt=[0.1 * i, 1, 0.2],
                                       kamera={"pos": [2, 2, 3], "ziel": [0, 1, 0]}, arten=["form"],
                                       pose={"name": "Gehen @ 0,8 s", "art": "clip", "clip": "gehen", "zeit": 0.8})
    auftraege.status_setzen(p, a["id"], "abnahme")
    if runde:
        runden.lebenszeichen(p, starten=True)
        runden.urteil(p, "zurueck", b, m, 1, None, "Läufer")
    k = fenster.kontext
    k.setze_projekt(p)
    k.aktualisieren()
    k.waehle(b, m, n)
    fenster.zeige("ansicht")
    s = fenster.seiten["ansicht"]
    s.neu()
    s.rundenleiste.aktualisieren()
    fenster.chat_leiste.oeffnen(True, merken=False)
    warte(sek=0.4)
    return s, vd


def _rechteck(w, bezug) -> QRect:
    return QRect(w.mapTo(bezug, w.rect().topLeft()), w.size())


def _sichtbar_im_bereich(w, s) -> bool:
    """Sichtbar und (falls in der rollenden Seite) wenigstens teilweise im sichtbaren Ausschnitt."""
    if not w.isVisible() or w.width() <= 0:
        return False
    if s.rollbereich.isAncestorOf(w):
        vp = s.rollbereich.viewport()
        return _rechteck(w, vp).intersects(vp.rect())
    return True


def _sichtbares_rechteck(w, fenster, s) -> QRect:
    """Rechteck im Fenster; Teile der rollenden Seite nur, soweit sie im sichtbaren Ausschnitt liegen."""
    r = _rechteck(w, fenster)
    for bereich in (s.rollbereich, s.spalte):
        if bereich.isAncestorOf(w):
            r = r.intersected(_rechteck(bereich.viewport(), fenster))
    return r


def _ueberlappungen(fenster, s) -> list[str]:
    teile = {"kopf": fenster._kopf, "rundenleiste": s.rundenleiste, "warteleiste": s.warteleiste, "werkzeuge": s.werkzeugleiste,
             "buehne": s.ansicht, "clipleiste": s.clipleiste, "versionen": s.versionen, "schublade": s.schublade,
             "kacheln": s.spalte, "chatleiste": fenster.chat_leiste, "navigation": fenster.navleiste, "fuss": fenster.fuss}
    r = {k: _sichtbares_rechteck(w, fenster, s) for k, w in teile.items() if _sichtbar_im_bereich(w, s)}
    ks = list(r)
    return [f"{a}×{b}" for i, a in enumerate(ks) for b in ks[i + 1:] if r[a].intersects(r[b])]


def _nichts_abgeschnitten(s):
    """Kein Teil der Seite ist schmaler als sein Inhalt verlangt (vorher: Schublade 360 statt ~380 px)."""
    assert not s.rollbereich.horizontalScrollBar().isVisible(), "Seite rollt waagerecht"
    if s.schublade.ist_offen():
        assert s.schublade.width() >= s.schublade.minimumSizeHint().width()
        sc = s.schublade.scroll()
        assert sc.widget().width() >= sc.widget().minimumSizeHint().width(), "Inhalt der Schublade abgeschnitten"
    assert s.ansicht.width() >= s.ansicht.minimumWidth()
    assert s.clipleiste.width() >= s.clipleiste.minimumSizeHint().width()


# ---------------------------------------------------------------------------------------------- Fehler 1: Schublade
def test_schublade_wuensche_bei_1184_ueberlappt_nichts(fenster, ws):
    s, _vd = _figur_mit_wuenschen(fenster, ws)
    fenster.resize(1184, 860)
    warte(sek=0.4)
    assert fenster.chat_leiste.ist_offen() and s.rundenleiste.isVisible()
    assert not _ueberlappungen(fenster, s)
    _nichts_abgeschnitten(s)
    s.schublade_oeffnen("wuensche")
    warte(sek=0.4)
    assert s.schublade.width() >= s._schublade_min() >= 360
    assert s.schublade.width() >= 375                      # braucht ~380 px (Kopf + „Erledigt · Ändern · Löschen“)
    assert not _ueberlappungen(fenster, s), _ueberlappungen(fenster, s)
    _nichts_abgeschnitten(s)
    # bei 1184 px reicht es nur ohne Kachelspalte und mit eingeklappter Chat-Leiste – beides kommt danach zurück
    assert s.spalte.isHidden() and not fenster.chat_leiste.ist_offen()
    s.schublade.schliessen()
    warte(sek=0.4)
    assert not s.spalte.isHidden() and fenster.chat_leiste.ist_offen()
    assert not _ueberlappungen(fenster, s)
    _nichts_abgeschnitten(s)


def test_schublade_bei_allen_breiten_ohne_ueberlappung(fenster, ws):
    s, _vd = _figur_mit_wuenschen(fenster, ws)
    for breite, hoehe in ((1184, 860), (1440, 900), (1536, 800), (1920, 1040), (2048, 1090), (2560, 1400)):
        fenster.resize(breite, hoehe)
        for fall in ("wuensche", "pruefen", "modell", "anpassen", None):
            s.schublade.schliessen()
            if fall:
                s.schublade_oeffnen(fall)
            warte(sek=0.25)
            assert not _ueberlappungen(fenster, s), (breite, fall, _ueberlappungen(fenster, s))
            _nichts_abgeschnitten(s)
            if breite >= 1920:                               # genug Platz: Kacheln und Chat bleiben stehen
                assert not s.spalte.isHidden() and fenster.chat_leiste.ist_offen()


def test_platz_plan_reihenfolge(fenster, ws):
    """Erst Kachelspalte schmaler, dann ausblenden, zuletzt Chat einklappen – und nie schmaler als nötig."""
    s, _vd = _figur_mit_wuenschen(fenster, ws, runde=False)
    s.schublade_oeffnen("wuensche")
    bm, sm = s._buehne_min(), s._schublade_min()
    breit = s.platz_plan(2000)
    assert breit["spalte"] and breit["schublade"] == 520 and not breit["chat_einklappen"]
    knapp = s.platz_plan(bm + sm + 272 + 20)
    assert knapp["spalte"] and knapp["schublade"] >= sm and knapp["spalte_breite"] >= 272
    ohne = s.platz_plan(bm + sm + 100)
    assert not ohne["spalte"] and ohne["schublade"] >= sm and not ohne["chat_einklappen"]
    eng = s.platz_plan(bm + sm - 50)
    assert eng["chat_einklappen"] and eng["schublade"] >= sm
    s.schublade.schliessen()
    zu = s.platz_plan(bm + 10 + 280)
    assert zu["spalte"] and zu["spalte_breite"] == 280 and zu["schublade"] == 0


def test_chat_wieder_aufgeklappt_hat_vorrang(fenster, ws):
    """Klappt man den Chat bei offener Schublade selbst wieder auf, obwohl es nicht passt, geht die Schublade zu."""
    s, _vd = _figur_mit_wuenschen(fenster, ws)
    fenster.resize(1184, 860)
    s.schublade_oeffnen("wuensche")
    warte(sek=0.3)
    assert not fenster.chat_leiste.ist_offen()
    fenster.chat_leiste.oeffnen(True, merken=False)
    warte(sek=0.4)
    assert fenster.chat_leiste.ist_offen() and not s.schublade.ist_offen()
    assert not _ueberlappungen(fenster, s)


# ---------------------------------------------------------------------------------------------- Fehler 2: Mindesthöhe
def test_mindesthoehe_passt_auf_1080p_und_1440p_bei_125(fenster, ws):
    s, _vd = _figur_mit_wuenschen(fenster, ws)
    from app.hauptfenster import NAV_MIN_HOEHE
    for fall in (None, "wuensche", "pruefen", "pruefstand", "clip"):
        s.schublade.schliessen()
        if fall == "pruefstand":
            s.pruefstand_starten()
        elif fall == "clip":
            s.clipleiste.waehle("winken")
            s.clipleiste._clip_stand({"name": "winken", "zeit": 0.4, "dauer": 1.0, "laeuft": False})
        elif fall:
            s.schublade_oeffnen(fall)
        warte(sek=0.25)
        h = fenster.minimumSizeHint().height()
        assert h <= MIN_HOEHE_ZIEL, (fall, h)
        assert s.minimumSizeHint().height() <= 300, "die 3D-Seite darf die Fensterhöhe nicht bestimmen (sie rollt)"
        for b, hh in (P1080_125, P1440_125):
            fenster.resize(b, hh)
            warte(sek=0.2)
            assert fenster.height() == hh and fenster.width() == b, (fall, b, fenster.size())
            assert not _ueberlappungen(fenster, s), (fall, b, _ueberlappungen(fenster, s))
            _nichts_abgeschnitten(s)
        # 1080p bei 125 %: alles sichtbar ohne Rollen, solange keine Schublade die Bühne schmal macht
        fenster.resize(*P1080_125)
        warte(sek=0.2)
        if fall in (None, "clip"):
            assert not s.rollbereich.verticalScrollBar().isVisible(), fall
    assert all(fenster.nav[k].minimumSizeHint().height() == NAV_MIN_HOEHE for k in ("auftraege", "ansicht", "einstellungen"))


def test_kachelspalte_rollt_statt_die_seite_hoch_zu_machen(fenster, ws):
    s, _vd = _figur_mit_wuenschen(fenster, ws)
    assert s.spalte.minimumSizeHint().height() <= 200
    assert s.spalte.widget().minimumSizeHint().height() > 400        # der Inhalt ist hoch – er rollt in der Spalte


# ---------------------------------------------------------------------------------------------- Fehler 3: Zustandsknopf
class _FakeAnsicht(QObject):
    clip_stand = Signal(dict)
    zustand_stand = Signal(dict)

    def __getattr__(self, name):
        if name.startswith(("clip_", "zustand_")):
            return lambda *a: None
        raise AttributeError(name)


def test_zustandsknopf_zeigt_clip_pose_viele_zustaende(fenster, ws):
    from app.ui.listenwahl import ListenWahl
    s, _vd = _figur_mit_wuenschen(fenster, ws, runde=False)
    assert isinstance(s.zustand_segment, ListenWahl)
    assert s.zustand_anzeige() == "Ruhe"
    cl = s.clipleiste
    cl.waehle("winken")
    cl._clip_stand({"name": "winken", "zeit": 0.4, "dauer": 1.0, "laeuft": False})
    assert s.zustand_anzeige() == "Clip: Winken, Pose 0,4 s"
    assert "Clip: Winken, Pose 0,4 s" in s.zustand_segment.knopf.text() and "Ruhe" not in s.zustand_segment.knopf.text()
    cl._clip_stand({"name": "winken", "zeit": 0.55, "dauer": 1.0, "laeuft": True})
    cl._play_knopf(True)
    cl._clip_stand({"name": "winken", "zeit": 0.6, "dauer": 1.0, "laeuft": True})
    assert s.zustand_anzeige() == "Clip: Winken läuft"
    cl.pause()
    cl._clip_stand({"name": "winken", "zeit": 0.7, "dauer": 1.0, "laeuft": False})
    assert s.zustand_anzeige() == "Clip: Winken, Pose 0,7 s"
    # einen Zustand wählen: Clip endet, der Knopf zeigt wieder den Zustand
    z = s.zustaende()[2]
    s.zustand_waehlen(z["id"], weich=False)
    assert s.zustand_anzeige() == s.zustand_segment.text() and "Clip:" not in s.zustand_anzeige()
    # im Vergleich gibt es keine Clip-Pose
    cl._clip_stand({"name": "winken", "zeit": 0.4, "dauer": 1.0, "laeuft": False})
    assert s.sicht_text() is not None
    s._vgl_version = 1
    assert s.sicht_text() is None
    s._vgl_version = None


def test_zustandschips_zeigen_clip_pose_wenige_zustaende(fenster, ws):
    from app.ui.bausteine import Segment
    from tests import demo_glb
    s, vd = _figur_mit_wuenschen(fenster, ws, runde=False)
    demo_glb.klappwand(vd / "modell.glb")
    s.neu()
    warte(sek=0.3)
    assert isinstance(s.zustand_segment, Segment)
    cl = s.clipleiste
    clips = [e for e in cl.eintraege if e["art"] == "clip"]
    assert clips
    name = clips[0]["name"]
    cl.waehle(name)
    cl._clip_stand({"name": name, "zeit": 0.25, "dauer": clips[0]["dauer"] or 1.0, "laeuft": False})
    assert s.zustand_segment.index() == -1                              # kein Chip mehr „aktiv“
    assert not cl.z_sicht.isHidden() and cl.z_sicht.text().startswith("🎬 Clip:") and "Pose 0,2" in cl.z_sicht.text()
    assert s.zustand_anzeige() == cl.z_sicht.text()
    cl.stopp()
    assert cl.z_sicht.isHidden() and s.zustand_segment.index() >= 0
    assert s.zustand_anzeige() == s.zustand_segment.text()


def test_clipleiste_mindestbreite_ist_die_zweizeilige(fenster):
    """Einmal einzeilig, durfte die Leiste vorher nicht mehr schmaler werden als beide Teile nebeneinander."""
    from app.ui.clipleiste import ClipLeiste
    cl = ClipLeiste(_FakeAnsicht())
    cl.setze({"clips": [{"name": f"clip_{i}", "dauer": 1.0} for i in range(3)], "zustaende": []})
    cl._zeilen(True)
    zwei = max(cl.zustand_leiste.minimumSizeHint().width(), cl.spieler.minimumSizeHint().width())
    assert cl.minimumSizeHint().width() <= zwei + 30
    assert cl.einzeilig_braucht() > cl.minimumSizeHint().width()
    cl.deleteLater()


# ---------------------------------------------------------------------------------------------- Fehler 4: Kopfleiste
def test_kopfleiste_stufen_passen_bei_allen_breiten(fenster, ws):
    s, _vd = _figur_mit_wuenschen(fenster, ws, runde=False)
    fenster._gpu_setzen("GPU: frei · 0,5 / 10 GB", "GPU frei", "ok")
    stufen = []
    kopf = fenster._kopf
    for breite in (1184, 1440, 1536, 1920, 2048, 2560):
        fenster.resize(breite, 900)
        warte(sek=0.3)
        lay = kopf.layout()
        assert lay.minimumSize().width() <= kopf.width(), (breite, fenster._kopf_stufe, lay.minimumSize().width(), kopf.width())
        teile = [lay.itemAt(i) for i in range(lay.count())
                 if lay.itemAt(i).widget() is not None and lay.itemAt(i).widget().isVisible()]
        for it in teile:                                                # jedes Teil bekommt mindestens seine Mindestbreite
            w = it.widget()
            assert w.width() >= it.minimumSize().width(), (breite, type(w).__name__, w.width())
            assert w.geometry().right() <= kopf.width(), (breite, type(w).__name__)
        sichtbar = [it.widget() for it in teile]
        for i, a in enumerate(sichtbar):
            for b in sichtbar[i + 1:]:
                assert not a.geometry().intersects(b.geometry()), (breite, type(a).__name__, type(b).__name__)
        stufen.append(fenster._kopf_stufe)
    assert stufen == sorted(stufen, reverse=True), stufen              # breiter → nie mehr ausgeblendet
    assert stufen[-1] == 0 and stufen[0] >= 3
    assert fenster.welt_schalter.knoepfe[0].text() == "🧊 3D kneten"


def test_kopfleiste_neu_bei_langem_projektnamen(fenster, ws):
    """Ändert sich der Projektname, wird die Stufe neu gewählt (vorher ragte die Kopfleiste bei 1184 px hinaus)."""
    from core.dienste import projekte
    fenster.resize(1184, 860)
    warte(sek=0.3)
    p = projekte.anlegen("Ein ziemlich langer Projektname für die Kopfleiste", "godot")["id"]
    fenster._projekte_laden()
    fenster.kontext.setze_projekt(p)
    warte(sek=0.3)
    assert fenster._kopf.layout().minimumSize().width() <= fenster._kopf.width()
