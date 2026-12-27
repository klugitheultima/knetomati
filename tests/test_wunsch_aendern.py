"""Timo 27.12.: „✎ Ändern“ an einem Wunsch zeigt den ganzen Text in einem großen, mehrzeiligen Feld."""
from __future__ import annotations

from tests.test_gui import fenster, ws  # noqa: F401


def test_wunsch_aendern_dialog_zeigt_ganzen_text(fenster):
    from app.ui.dialoge import WunschAendernDialog
    lang = "Erste Zeile des Wunsches.\n" + "Sehr langer Text, der früher abgeschnitten war. " * 12
    d = WunschAendernDialog(fenster, 3, lang)
    assert d.text.toPlainText() == lang                    # mehrzeilig, vollständig
    assert d.width() >= 640 and d.text.minimumHeight() >= 180
    d.text.setPlainText("  neuer Text  ")
    d.ok.click()
    assert d.result() == d.DialogCode.Accepted and d.wert() == "neuer Text"


def test_wunsch_aendern_leer_wird_nicht_uebernommen(fenster):
    from app.ui.dialoge import WunschAendernDialog
    d = WunschAendernDialog(fenster, 1, "alt")
    d.text.setPlainText("   ")
    d.ok.click()
    assert d.result() != d.DialogCode.Accepted
