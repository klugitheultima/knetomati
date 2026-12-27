"""Pro Modell höchstens EIN offener Auftrag führend (Fall: Abnahme zurückgenommen, während schon ein Folgeauftrag existiert).

Ablauf wie im echten Fall: Auftrag A hat v2 geliefert, danach kommt Folgeauftrag B („v3 mit …“) dazu. Timo nimmt die
Abnahme von v2 zurück und schickt Wünsche an die KI. Erwartet: A wird nicht wiederbelebt, sondern in B zusammengeführt;
die Wünsche landen in B; nichts meldet mehr „wartet auf dich“, was bei der KI ist. Dazu: Doppel-Eintrag-Sperre im
Verlauf und alte unentschiedene Versionen (v1 „abnahme“ unter einer entschiedenen v2). Nur neutrale Demodaten."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication  # noqa: E402

_app = QApplication.instance() or QApplication([])

from core.dienste import auftraege, lieferung, projekte, versionen  # noqa: E402
from tests.test_gui import glb_wuerfel  # noqa: E402


def _vor(minuten: float) -> str:
    return (datetime.now().astimezone() - timedelta(minutes=minuten)).isoformat(timespec="seconds")


def _version(pid, b, m, status, erstellt, auftrag_id):
    n, vp = projekte.neue_version(pid, b, m)
    glb_wuerfel(vp / "modell.glb")
    versionen.manifest_schreiben(vp, {"modell": m, "version": n, "quelle": "skript", "lizenz": {"art": "eigen"},
                                      "status": status, "erstellt": erstellt,
                                      "eingaben": [f"auftrag:{auftrag_id}/anhaenge/bestand.glb"]})
    return n, vp


@pytest.fixture
def fall():
    """Projekt mit Modell „Lok“: v1 (unentschieden, „abnahme“), v2 abgenommen und mit Auftrag A geliefert,
    danach Folgeauftrag B freigegeben."""
    pid = projekte.anlegen("Demo", "dateien")["id"]
    b = projekte.bereich_anlegen(pid, "fahrzeuge")
    m = projekte.modell_anlegen(pid, b, "Lok")
    a = auftraege.anlegen(pid, {"titel": "Lok", "bereich": b, "modell": m, "weg": "skript"})
    auftraege.aendern(pid, a["id"], erstellt=_vor(300))
    auftraege.status_setzen(pid, a["id"], "freigegeben")
    auftraege.status_setzen(pid, a["id"], "abnahme", "v1 fertig")
    _version(pid, b, m, "abnahme", _vor(240), a["id"])
    n2, vp2 = _version(pid, b, m, "abgenommen", _vor(120), a["id"])
    lieferung.bereitstellen(pid, b, m, n2)
    assert auftraege.lade(pid, a["id"])["status"] == "bereitgestellt"
    bb = auftraege.anlegen(pid, {"titel": "Lok v3 mit Zusatzausrüstung", "id": "lok_zusatz", "bereich": b, "modell": m,
                                 "weg": "skript"})
    auftraege.aendern(pid, bb["id"], erstellt=_vor(60))
    auftraege.status_setzen(pid, bb["id"], "freigegeben", "Folgewunsch")
    return {"pid": pid, "b": b, "m": m, "a": a["id"], "bb": bb["id"], "n2": n2, "vp2": vp2}


def _kontext(f, n):
    from app.kontext import Kontext
    k = Kontext()
    k.setze_projekt(f["pid"])
    k.waehle(f["b"], f["m"], n)
    return k


def _meld():
    out = []
    return out, (lambda t, ok=True: out.append((t, ok)))


def _offen(f):
    return [a["id"] for a in auftraege.des_modells(f["pid"], f["b"], f["m"]) if a["status"] in auftraege.OFFEN]


# ---------------------------------------------------------------- 1. Zurücknehmen mit neuerem offenen Auftrag
def test_zuruecknehmen_fuehrt_alten_auftrag_in_den_neueren(fall):
    f = fall
    erg = lieferung.zuruecknehmen(f["pid"], f["b"], f["m"], f["n2"])
    assert erg == {"auftrag": f["a"], "zusammengefuehrt_in": f["bb"]}
    a, bb = auftraege.lade(f["pid"], f["a"]), auftraege.lade(f["pid"], f["bb"])
    assert a["status"] == "zusammengefuehrt" and a["zusammengefuehrt_in"] == f["bb"]
    assert a["verlauf"][-1]["notiz"] == "Abnahme von v2 zurückgenommen – weiter in Auftrag Lok v3 mit Zusatzausrüstung"
    assert "zusammengefuehrt_in: lok_zusatz" in auftraege.markdown(f["pid"], f["a"])
    # B: Status bleibt, Hinweis im Verlauf, sein Feld „notiz“ bleibt unangetastet
    assert bb["status"] == "freigegeben" and bb["notiz"] == "Folgewunsch"
    assert bb["verlauf"][-1]["hinweis"] is True and "Abnahme von v2 zurückgenommen" in bb["verlauf"][-1]["notiz"]
    # genau ein offener, führender Auftrag
    assert _offen(f) == [f["bb"]]
    assert auftraege.fuehrender(f["pid"], f["b"], f["m"])["id"] == f["bb"] == auftraege.zum_modell(f["pid"], f["b"], f["m"])["id"]
    # die Version wartet wieder auf Timo (das ist die Entscheidung, die er zurückgenommen hat)
    assert versionen.manifest_lesen(f["vp2"])["status"] == "abnahme"
    assert projekte.modell_lade(f["pid"], f["b"], f["m"])["status"] == "abnahme"
    assert not lieferung.liste(f["pid"])


def test_zuruecknehmen_ohne_neueren_auftrag_wie_bisher(fall):
    f = fall
    auftraege.status_setzen(f["pid"], f["bb"], "verworfen")
    erg = lieferung.zuruecknehmen(f["pid"], f["b"], f["m"], f["n2"])
    assert erg == {"auftrag": f["a"], "zusammengefuehrt_in": None}
    assert auftraege.lade(f["pid"], f["a"])["status"] == "abnahme"


def test_erneut_abnehmen_schliesst_den_folgeauftrag_nicht(fall):
    f = fall
    lieferung.zuruecknehmen(f["pid"], f["b"], f["m"], f["n2"])
    versionen.manifest_aendern(f["vp2"], status="abgenommen")
    lieferung.bereitstellen(f["pid"], f["b"], f["m"], f["n2"])
    assert auftraege.lade(f["pid"], f["bb"])["status"] == "freigegeben"        # jünger als v2: bleibt offen
    assert auftraege.lade(f["pid"], f["a"])["status"] == "zusammengefuehrt"


# ---------------------------------------------------------------- 2. Wünsche an die KI landen im führenden Auftrag
def test_ki_beauftragen_nach_zuruecknehmen_alles_konsistent(fall):
    from app.ui import entscheidung
    f = fall
    lieferung.zuruecknehmen(f["pid"], f["b"], f["m"], f["n2"])
    k = _kontext(f, f["n2"])
    assert [(v["modell"], v["version"]) for v in entscheidung.wartende_versionen(k)] == [(f["m"], 2)]
    assert entscheidung.auftrag_zum_modell(k)["id"] == f["bb"]
    meldungen, meld = _meld()
    assert entscheidung.ki_beauftragen(k, meld, "Mehr Schutz an der Front", ["form"])
    bb = auftraege.lade(f["pid"], f["bb"])
    assert bb["status"] == "zurueck" and bb["notiz"] == "Mehr Schutz an der Front" and bb["arten"] == ["form"]
    assert auftraege.lade(f["pid"], f["a"])["status"] == "zusammengefuehrt"
    assert projekte.modell_lade(f["pid"], f["b"], f["m"])["status"] == "zurueck"
    assert versionen.manifest_lesen(f["vp2"])["status"] == "zurueck"
    # nichts wartet mehr auf Timo – weder Version noch Auftrag
    assert entscheidung.wartende_versionen(k) == []
    assert not [a for a in auftraege.liste(f["pid"]) if a["status"] == "abnahme"]
    assert _offen(f) == [f["bb"]]
    assert f["bb"] in meldungen[-1][0]


def test_ki_beauftragen_repariert_wiederbelebten_alten_auftrag(fall):
    """Zustand wie nach dem alten Fehler: A wieder „abnahme“, B „freigegeben“ – A wird beim Abschicken zusammengeführt."""
    from app.ui import entscheidung
    f = fall
    auftraege.status_setzen(f["pid"], f["a"], "abnahme", "Abnahme zurückgenommen")      # altes Verhalten nachgestellt
    versionen.manifest_aendern(f["vp2"], status="abnahme")
    k = _kontext(f, f["n2"])
    assert entscheidung.auftrag_zum_modell(k)["id"] == f["bb"]                        # der neueste offene führt
    _, meld = _meld()
    assert entscheidung.ki_beauftragen(k, meld, "Mehr Schutz", ["form"])
    a = auftraege.lade(f["pid"], f["a"])
    assert a["status"] == "zusammengefuehrt" and a["zusammengefuehrt_in"] == f["bb"]
    assert a["verlauf"][-1]["notiz"].startswith("Wünsche zu v2 an die KI geschickt – weiter in Auftrag")
    assert _offen(f) == [f["bb"]]


def test_auftrag_der_version_und_verfolgen(fall):
    f = fall
    man = versionen.manifest_lesen(f["vp2"])
    assert auftraege.auftrag_der_version(f["pid"], f["m"], 2, man) == f["a"]
    assert auftraege.auftrag_der_version(f["pid"], f["m"], 2, {}) == f["a"]              # über „Lieferung lok_v2“
    lieferung.zuruecknehmen(f["pid"], f["b"], f["m"], f["n2"])
    assert auftraege.verfolgen(f["pid"], f["a"])["id"] == f["bb"]
    auftraege.status_setzen(f["pid"], f["bb"], "verworfen")
    # kein offener mehr: der Auftrag der Version wird verfolgt – B ist verworfen, A zusammengeführt → keiner führt
    assert auftraege.fuehrender(f["pid"], f["b"], f["m"], f["a"]) is None


# ---------------------------------------------------------------- 3. Doppel-Eintrag-Sperre
def test_doppelter_verlaufseintrag_wird_nicht_geschrieben(fall):
    f = fall
    p, aid = f["pid"], f["bb"]
    n0 = len(auftraege.lade(p, aid)["verlauf"])
    auftraege.status_setzen(p, aid, "zurueck", "1) Mehr Schutz", arten=["form"])
    auftraege.status_setzen(p, aid, "zurueck", "1) Mehr Schutz", arten=["form"])                 # Doppelklick
    auftraege.status_setzen(p, aid, "zurueck", "1) Mehr Schutz; 1) Mehr Schutz", arten=["form"])  # „X; X“
    a = auftraege.lade(p, aid)
    assert len(a["verlauf"]) == n0 + 1 and a["notiz"] == "1) Mehr Schutz"
    auftraege.status_setzen(p, aid, "zurueck", "1) Mehr Schutz; 2) Neues", arten=["form"])        # anderer Text: neu
    assert len(auftraege.lade(p, aid)["verlauf"]) == n0 + 2
    # gleicher Text, aber lange her: gilt als neuer Eintrag
    a = auftraege.lade(p, aid)
    a["verlauf"][-1]["zeit"] = _vor(30)
    auftraege.aendern(p, aid, verlauf=a["verlauf"])
    auftraege.status_setzen(p, aid, "zurueck", "1) Mehr Schutz; 2) Neues", arten=["form"])
    assert len(auftraege.lade(p, aid)["verlauf"]) == n0 + 3


def test_zweites_abschicken_verdoppelt_den_wunschtext_nicht(fall):
    """Echter Ablauf: Markierung → „KI beauftragen“ schreibt den ganzen Text in die Anmerkung der Version; ein zweites
    Abschicken 30 s später ergab „X; X“ und einen zweiten Verlaufseintrag."""
    from app.ui import entscheidung
    f = fall
    versionen.markierung_hinzu(f["vp2"], "Mehr Schutz an der Front", [0, 1, 2], {"pos": [1, 1, 1], "ziel": [0, 0, 0]})
    k = _kontext(f, f["n2"])
    _, meld = _meld()
    t1 = entscheidung.wunsch_text(f["vp2"])
    assert entscheidung.ki_beauftragen(k, meld, t1, ["form"])
    t2 = entscheidung.wunsch_text(f["vp2"])
    assert t2 == t1 == "1) Mehr Schutz an der Front"
    assert entscheidung.wunsch_text(f["vp2"], frei=t1 + "; dazu Seitenschutz") == t1 + "; dazu Seitenschutz"
    assert entscheidung.ki_beauftragen(k, meld, t2, ["form"])
    zurueck = [e for e in auftraege.lade(f["pid"], f["bb"])["verlauf"] if e["status"] == "zurueck"]
    assert len(zurueck) == 1


# ---------------------------------------------------------------- 4. Alte unentschiedene Versionen
def test_alte_unentschiedene_version_wartet_nicht(fall):
    """v1 steht noch auf „abnahme“, v2 ist entschieden: „Wartet auf dich“ schaut nur auf die neueste Version."""
    from app.ui import entscheidung
    f = fall
    k = _kontext(f, f["n2"])
    md = projekte.modell_pfad(f["pid"], f["b"], f["m"])
    assert versionen.manifest_lesen(md / "versionen" / "v1")["status"] == "abnahme"
    assert entscheidung.wartende_versionen(k) == []                                  # v2 abgenommen
    assert entscheidung.fortschritt(k) == (1, 1)
    lieferung.zuruecknehmen(f["pid"], f["b"], f["m"], f["n2"])
    _, meld = _meld()
    entscheidung.ki_beauftragen(k, meld, "Mehr Schutz", ["form"])                    # v2 zurück
    assert entscheidung.wartende_versionen(k) == [] and entscheidung.fortschritt(k) == (1, 1)
    # eine neue Version v3 wartet wieder – auch wenn v2 in dieser Sitzung weggeschickt wurde (andere Nummer)
    n3, _ = _version(f["pid"], f["b"], f["m"], "abnahme", _vor(1), f["bb"])
    assert [(v["version"]) for v in entscheidung.wartende_versionen(k)] == [n3]


# ---------------------------------------------------------------- 27.12.: Auftrag blieb nach Lieferung auf „in Arbeit“
def _modell_in_arbeit(start_vor: float, version_vor: float):
    pid = projekte.anlegen("Demo", "dateien")["id"]
    b = projekte.bereich_anlegen(pid, "fahrzeuge")
    m = projekte.modell_anlegen(pid, b, "Wagen")
    a = auftraege.anlegen(pid, {"titel": "Wagen", "bereich": b, "modell": m, "weg": "skript"})
    auftraege.aendern(pid, a["id"], erstellt=_vor(600))
    auftraege.status_setzen(pid, a["id"], "in_arbeit", "Nachbesserung beginnt")
    v = auftraege.lade(pid, a["id"])
    v["verlauf"][-1]["zeit"] = _vor(start_vor)
    auftraege.aendern(pid, a["id"], verlauf=v["verlauf"])
    n, _vp = _version(pid, b, m, "abgenommen", _vor(version_vor), a["id"])
    return pid, b, m, a["id"], n


def test_lieferung_schliesst_vergessenen_in_arbeit_auftrag():
    """Worker hat nach dem Bau nicht „abnahme“ gemeldet, Timo nimmt die Version trotzdem ab und liefert."""
    pid, b, m, aid, n = _modell_in_arbeit(start_vor=120, version_vor=60)
    lieferung.bereitstellen(pid, b, m, n)
    assert auftraege.lade(pid, aid)["status"] == "bereitgestellt"


def test_lieferung_laesst_laufende_nachbesserung_offen():
    """Arbeit begann NACH der gelieferten Version: das ist eine laufende Nachbesserung und bleibt „in Arbeit“."""
    pid, b, m, aid, n = _modell_in_arbeit(start_vor=30, version_vor=60)
    lieferung.bereitstellen(pid, b, m, n)
    assert auftraege.lade(pid, aid)["status"] == "in_arbeit"


def test_unveraendert_erneut_vorgelegt_erscheint_wieder_in_entscheiden():
    """27.12.: KI setzt den Auftrag nach einer Klärung wieder auf „abnahme“, ohne neue Version. Die zurückgegebene
    Version muss dann wieder zur Abnahme stehen (sonst 13 „Wartet auf dich“, aber nur 8 in „Entscheiden“)."""
    pid = projekte.anlegen("Demo", "dateien")["id"]
    b = projekte.bereich_anlegen(pid, "fahrzeuge")
    m = projekte.modell_anlegen(pid, b, "Kran")
    a = auftraege.anlegen(pid, {"titel": "Kran", "bereich": b, "modell": m, "weg": "skript"})
    n, vp = _version(pid, b, m, "zurueck", _vor(60), a["id"])
    auftraege.status_setzen(pid, a["id"], "zurueck", "Frage klären")
    auftraege.status_setzen(pid, a["id"], "abnahme", "unverändert, geklärt")
    man = versionen.manifest_lesen(vp)
    assert man["status"] == "abnahme" and man["erneut_vorgelegt"]["notiz"] == "unverändert, geklärt"
    assert projekte.modell_lade(pid, b, m)["status"] == "abnahme"


def test_abgenommene_version_wird_nicht_wieder_geoeffnet():
    pid = projekte.anlegen("Demo", "dateien")["id"]
    b = projekte.bereich_anlegen(pid, "fahrzeuge")
    m = projekte.modell_anlegen(pid, b, "Kran")
    a = auftraege.anlegen(pid, {"titel": "Kran", "bereich": b, "modell": m, "weg": "skript"})
    n, vp = _version(pid, b, m, "abgenommen", _vor(60), a["id"])
    auftraege.status_setzen(pid, a["id"], "abnahme", "x")
    assert versionen.manifest_lesen(vp)["status"] == "abgenommen"
