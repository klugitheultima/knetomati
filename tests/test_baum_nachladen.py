"""Projektbaum lädt von außen angelegte Bereiche, Modelle und Versionen selbst nach (ohne Neustart)."""

from __future__ import annotations

from tests.test_gui import fenster, warte, ws  # noqa: F401  (Fixtures)


def _namen(baum) -> list[str]:
    from PySide6.QtWidgets import QTreeWidgetItemIterator
    out = []
    it = QTreeWidgetItemIterator(baum.baum)
    while it.value():
        d = it.value().data(0, 256)        # Qt.UserRole
        if d:
            out.append("/".join(str(x) for x in d[1:3]))
        it += 1
    return out


def test_stand_aendert_sich_bei_neuem_bereich_modell_version(ws):
    from core.dienste import projekte
    p = projekte.anlegen("Demo", "godot")
    s0 = projekte.stand()
    assert projekte.stand() == s0                       # nichts geändert: gleich
    b = projekte.bereich_anlegen(p["id"], "Figuren")
    s1 = projekte.stand()
    assert s1 != s0
    m = projekte.modell_anlegen(p["id"], b, "Wache")
    s2 = projekte.stand()
    assert s2 != s1
    projekte.neue_version(p["id"], b, m)
    assert projekte.stand() != s2


def test_baum_zeigt_von_aussen_angelegten_bereich(fenster, ws):
    from core.dienste import projekte
    p = projekte.anlegen("Demo", "godot")
    fenster.aktualisiere_projektliste()
    fenster.kontext.setze_projekt(p["id"])
    fenster.kontext.aktualisieren()
    baum = fenster.baum
    assert not any(n.startswith("figuren") for n in _namen(baum))
    # „Ein anderer Worker“ legt Bereich + Modell + Version direkt auf der Platte an – die Oberfläche weiß nichts davon
    b = projekte.bereich_anlegen(p["id"], "Figuren")
    m = projekte.modell_anlegen(p["id"], b, "Wache")
    projekte.neue_version(p["id"], b, m)
    signale = []
    baum.von_aussen.connect(lambda: signale.append(1))
    assert baum.pruefe_platte() is True                # der Zeitgeber ruft genau das alle paar Sekunden
    assert "figuren/" in "|".join(n + "/" for n in _namen(baum))
    assert f"{b}/{m}" in _namen(baum) and signale
    assert baum.pruefe_platte() is False               # keine weitere Änderung: kein Neuaufbau


def test_baum_prueft_von_selbst(fenster, ws, monkeypatch):
    from core.dienste import projekte
    p = projekte.anlegen("Demo", "godot")
    fenster.aktualisiere_projektliste()
    fenster.kontext.setze_projekt(p["id"])
    fenster.kontext.aktualisieren()
    baum = fenster.baum
    baum._wacht.setInterval(100)
    b = projekte.bereich_anlegen(p["id"], "Fahrzeuge")
    m = projekte.modell_anlegen(p["id"], b, "Laster")
    assert warte(lambda: f"{b}/{m}" in _namen(baum), 5)
    # neues Projekt von außen: erscheint auch in der Projektauswahl oben
    q = projekte.anlegen("Zweites", "godot")
    assert warte(lambda: fenster.combo.findData(q["id"]) >= 0, 5)
