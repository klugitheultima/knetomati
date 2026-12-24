"""UI11: Kurzmeldungen oben mittig in der Titelzeile statt unten rechts – sie verdecken keine Knöpfe und lassen Klicks durch.

Nur neutrale Demodaten (Temp-Werkstatt, Würfel-GLB)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest

from tests.test_gui import _auswahl, fenster, warte, ws  # noqa: F401


def _rect(w, bezug) -> QRect:
    return QRect(w.mapTo(bezug, QPoint(0, 0)), w.size())


def _toast(f):
    warte(sek=0.4)                                    # Einblenden + Nachplatzieren nach dem Layout
    t = f.toasts.aktuell()
    assert t is not None and t.isVisible()
    return t


def _keine_knoepfe_verdeckt(f, t):
    from app.ui.toast import klickbar
    from PySide6.QtWidgets import QWidget
    c = f.centralWidget()
    r = t.geometry()
    for w in c.findChildren(QWidget):
        if w.isVisible() and not w.isWindow() and klickbar(w) and w is not t.knopf:
            assert not _rect(w, c).intersects(r), f"Meldung liegt über {type(w).__name__} {getattr(w, 'text', lambda: '')()!r}"


def _nicht_unten_rechts(f, t):
    c = f.centralWidget()
    assert t.geometry().bottom() < c.height() * 0.4, "Meldung muss oben stehen"
    assert abs(t.geometry().center().x() - c.width() / 2) < c.width() * 0.25, "Meldung muss ungefähr mittig stehen"


def test_3d_meldung_steht_in_der_kopfzeile_mit_dem_modellnamen(fenster, ws):
    _auswahl(fenster, ws, name="Rohr")
    fenster.zeige("ansicht")
    warte(sek=1.0)
    s = fenster.seiten["ansicht"]
    fenster.melde("Abgenommen: Rohr v1 – liegt in den Lieferungen.")
    t = _toast(fenster)
    c = fenster.centralWidget()
    kopf = _rect(s._modellkopf, c)
    titel = _rect(s.titel, c)
    r = t.geometry()
    assert kopf.top() - 4 <= r.center().y() <= kopf.bottom() + 4             # in der Titelzeile
    assert r.left() > titel.left() + s.titel.fontMetrics().horizontalAdvance(s.titel.text())   # rechts neben dem Namen
    assert abs(r.center().x() - kopf.center().x()) < 200                    # mittig in der Zeile
    assert t.testAttribute(Qt.WA_TransparentForMouseEvents)
    _keine_knoepfe_verdeckt(fenster, t)
    _nicht_unten_rechts(fenster, t)


def test_entscheiden_meldung_in_der_titelzeile(fenster, ws):
    _auswahl(fenster, ws)
    fenster.zeige("abnahme")
    warte(sek=0.6)
    s = fenster.seiten["abnahme"]
    fenster.melde("Zurückgegeben – sagt der KI-Session Bescheid.", "info")
    t = _toast(fenster)
    c = fenster.centralWidget()
    titel = _rect(s.titel, c)
    r = t.geometry()
    assert titel.top() - 6 <= r.center().y() <= titel.bottom() + 6
    assert r.left() > titel.left() + s.titel.fontMetrics().horizontalAdvance(s.titel.text())
    assert r.right() < _rect(s.b_alle, c).left()
    _keine_knoepfe_verdeckt(fenster, t)


def test_jede_ansicht_oben_mittig_ohne_knoepfe_zu_verdecken(fenster, ws):
    _auswahl(fenster, ws)
    for key in ("auftraege", "werkstatt", "ansicht", "abnahme", "projekt", "bibliothek", "wissen"):
        fenster.zeige(key)
        warte(sek=0.8 if key == "ansicht" else 0.3)
        fenster.melde(f"Hinweis: Probe in {key} – bitte weiterarbeiten.", "warn")
        t = _toast(fenster)
        _nicht_unten_rechts(fenster, t)
        _keine_knoepfe_verdeckt(fenster, t)
        t.schliessen()
        t._seit = 0.0                          # Mindestzeit für die Probe aufheben
        warte(sek=0.35)


def test_schmales_fenster_meldung_bleibt_oben(fenster, ws):
    _auswahl(fenster, ws)
    fenster.resize(1184, 760)
    fenster.zeige("ansicht")
    warte(sek=0.8)
    fenster.melde("Gespeichert: eine ziemlich lange Meldung, die in der Kopfzeile umbrechen darf, ohne etwas zu verdecken.")
    t = _toast(fenster)
    assert t.geometry().top() < 200
    _keine_knoepfe_verdeckt(fenster, t)


def test_klicks_gehen_durch_die_meldung(fenster, ws):
    """Selbst wenn eine Meldung über einem Knopf läge: der Klick landet beim Knopf."""
    fenster.melde("Info: liegt absichtlich über dem Baum-Knopf.", "info")
    t = _toast(fenster)
    c = fenster.centralWidget()
    ziel = _rect(fenster.b_baum, c)
    t.setze_platz(ziel.adjusted(-20, -6, 200, 6))
    warte(sek=0.1)
    mitte = ziel.center()
    unter = c.childAt(mitte)
    assert unter is fenster.b_baum or fenster.b_baum.isAncestorOf(unter)
    vorher = fenster.b_baum.isChecked()
    QTest.mouseClick(fenster.windowHandle(), Qt.LeftButton, Qt.NoModifier, fenster.centralWidget().mapTo(fenster, mitte))
    warte(sek=0.1)
    assert fenster.b_baum.isChecked() != vorher


def test_knopf_in_der_meldung_bleibt_anklickbar(fenster, ws):
    gedrueckt = []
    fenster.melde("Im Papierkorb.", "info", knopf=("Rückgängig", lambda: gedrueckt.append(1)))
    t = _toast(fenster)
    k = t.knopf
    assert k is not None and k.isVisible() and not k.testAttribute(Qt.WA_TransparentForMouseEvents)
    c = fenster.centralWidget()
    assert t.geometry().contains(_rect(k, c))                     # sitzt in der Meldung
    p = _rect(k, c).center()
    assert c.childAt(p) is k
    QTest.mouseClick(fenster.windowHandle(), Qt.LeftButton, Qt.NoModifier, c.mapTo(fenster, p))
    warte(sek=0.4)
    assert gedrueckt == [1] and fenster.toasts.aktuell() is None


def test_neueste_ersetzt_alte_fehler_bleiben_kurz_stehen(fenster, ws):
    st = fenster.toasts
    fenster.melde("Info eins", "info")
    fenster.melde("Info zwei", "info")
    warte(sek=0.4)
    assert st.aktuelle_texte() == ["Info zwei"]                    # nur eine Meldung, die neueste
    fenster.melde("Fehler: kaputt", "fehler")
    fenster.melde("Info drei", "info")                             # muss warten, der Fehler bleibt stehen
    warte(sek=0.3)
    assert st.aktuell().text.text() == "Fehler: kaputt" and "Info drei" in st.aktuelle_texte()
    assert warte(lambda: st.aktuell() is not None and st.aktuell().text.text() == "Info drei", sek=5)
    assert st.aktuelle_texte() == ["Info drei"]
