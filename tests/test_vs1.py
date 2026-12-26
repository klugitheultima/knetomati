"""VS1: Versionsschutz – eine abgelegte Version (mit Manifest) wird nicht stillschweigend geleert oder überschrieben.

Alles in der Temp-Werkstatt (conftest). Nachgestellt werden die Wege alter Ablage-Skripte: eigene Version „wieder-
verwenden“ (Dateien löschen, neu kopieren, Manifest neu) und „ersetzen“ (Vorschauen löschen, GLB darüber kopieren).
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.dienste import _datei as d  # noqa: E402
from core.dienste import papierkorb, projekte, versionen, versionsschutz  # noqa: E402

pytestmark = pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignoriert chmod a-w")


def _schreibbar(p: Path) -> bool:
    return bool(p.stat().st_mode & stat.S_IWUSR)


@pytest.fixture
def version():
    """Projekt/Bereich/Modell mit einer frisch abgelegten v1 (GLBs, Vorschau, Beilage, Wünsche)."""
    pid = projekte.anlegen("P", "godot")["id"]
    b = projekte.bereich_anlegen(pid, "umgebung")
    m = projekte.modell_anlegen(pid, b, "Schranke")
    n, vd = projekte.neue_version(pid, b, m)
    (vd / "modell.glb").write_bytes(b"glb0" * 100)
    (vd / "modell_lod1.glb").write_bytes(b"glb1" * 50)
    (vd / "vorschau" / "ansicht_0.png").write_bytes(b"png")
    (vd / "beilagen").mkdir()
    (vd / "beilagen" / "zustaende.json").write_text('{"zustaende": []}\n')
    (vd / "teile.json").write_text("[]\n")
    versionen.markierung_hinzu(vd, "Balken länger", punkt=[0, 1, 0])
    versionen.manifest_schreiben(vd, {
        "modell": m, "version": n, "quelle": "skript", "von": "XY1", "status": "abnahme",
        "dateien": {"modell.glb": d.sha256_datei(vd / "modell.glb"),
                    "beilagen/zustaende.json": d.sha256_datei(vd / "beilagen" / "zustaende.json")}})
    return pid, b, m, n, vd


# ------------------------------------------------------------------------------------------------- Schreibschutz
def test_datendateien_nach_ablegen_schreibgeschuetzt(version):
    *_, vd = version
    for rel in ("modell.glb", "modell_lod1.glb", "vorschau/ansicht_0.png", "beilagen/zustaende.json", "teile.json"):
        assert not _schreibbar(vd / rel), rel
        assert versionsschutz.ist_schreibgeschuetzt(vd / rel)
    # was die App später ändert, bleibt beschreibbar
    for rel in ("manifest.json", "markierungen.json"):
        assert _schreibbar(vd / rel), rel
    # Ordner bleiben beschreibbar (Manifest atomar ersetzen, Wunschbilder anlegen, Papierkorb verschieben)
    assert _schreibbar(vd) and _schreibbar(vd / "vorschau")


def test_ist_datendatei_zuordnung(tmp_path):
    vd = tmp_path / "m" / "versionen" / "v3"
    ja = ["modell.glb", "modell_jung_lod1.glb", "teile.json", "materialzuordnung.json", "vorschau/a.png",
          "beilagen/grundriss.json", "teile/Arm.glb", "texturen/x.png"]
    nein = ["manifest.json", "markierungen.json", "bericht.md", "wunschbilder/m1.png", "markierungen/w.png",
            ".tmp_abc.glb", "notizen.txt"]
    for rel in ja:
        assert versionsschutz.ist_datendatei(vd, vd / rel), rel
    for rel in nein:
        assert not versionsschutz.ist_datendatei(vd, vd / rel), rel
    assert versionsschutz.version_von(vd / "beilagen" / "x.json") == vd
    assert versionsschutz.version_von(tmp_path / "irgendwo" / "x.json") is None


def test_ueberschreiben_per_kopie_scheitert(version):
    *_, vd = version
    quelle = vd.parent.parent / "neu.glb"
    quelle.write_bytes(b"NEU")
    with pytest.raises(PermissionError):             # Muster „ersetzen“: shutil.copy über die alte GLB
        shutil.copy(quelle, vd / "modell.glb")
    with pytest.raises(PermissionError):
        (vd / "modell.glb").write_bytes(b"")          # Leeren durch Abschneiden
    with pytest.raises(PermissionError):              # atomares Ersetzen der Programmhelfer
        d.kopieren(quelle, vd / "modell.glb")
    with pytest.raises(PermissionError):
        d.schreiben(vd / "vorschau" / "ansicht_0.png", b"x")
    assert (vd / "modell.glb").read_bytes() == b"glb0" * 100


def test_app_aenderungen_laufen_weiter(version):
    """Abnahme, Zurückgeben, Anmerkung, Wünsche abhaken – alles schreibt manifest.json/markierungen.json."""
    *_, vd = version
    versionen.manifest_aendern(vd, status="zurueck", anmerkung="Balken länger")
    versionen.markierung_erledigt(vd, 1, notiz="erledigt")
    versionen.markierung_hinzu(vd, "Farbe", punkt=None)
    (vd / "wunschbilder").mkdir()
    (vd / "wunschbilder" / "m2.png").write_bytes(b"png")
    versionen.manifest_aendern(vd, status="abgenommen")
    assert versionen.manifest_lesen(vd)["status"] == "abgenommen"
    assert len(versionen.markierungen_lesen(vd)) == 2


def test_lieferung_kopien_sind_beschreibbar(version):
    pid, b, m, n, vd = version
    versionen.manifest_aendern(vd, status="abgenommen")
    from core.dienste import lieferung
    ziel = lieferung.bereitstellen(pid, b, m, n)
    assert (ziel / "modell.glb").read_bytes() == (vd / "modell.glb").read_bytes()
    assert _schreibbar(ziel / "modell.glb") and _schreibbar(ziel / "vorschau" / "ansicht_0.png")
    ziel2 = lieferung.bereitstellen(pid, b, m, n)        # zweimal bereitstellen: alte Lieferung wird ersetzt
    assert ziel2 == ziel
    lieferung.zuruecknehmen(pid, b, m, n)
    assert versionen.manifest_lesen(vd)["status"] == "abnahme"


def test_papierkorb_verschieben_zurueck_und_leeren(version):
    pid, b, m, n, vd = version
    meta = papierkorb.loeschen(pid, b, m, n)
    assert not vd.exists()
    papierkorb.wiederherstellen(meta["eintrag"])
    assert (vd / "modell.glb").is_file() and not _schreibbar(vd / "modell.glb")
    meta = papierkorb.loeschen(pid, b, m, n)
    assert papierkorb.endgueltig_leeren(meta["eintrag"]) == 1


# ------------------------------------------------------------------------------------------------- API
def test_zweites_manifest_wird_verweigert(version):
    *_, vd = version
    alt = (vd / "manifest.json").read_text()
    with pytest.raises(versionen.VersionGeschuetzt) as e:
        versionen.manifest_schreiben(vd, {"modell": "x", "version": 1})
    assert "neue Version" in str(e.value)
    assert isinstance(e.value, PermissionError)
    assert (vd / "manifest.json").read_text() == alt


def test_ueberschreiben_nur_mit_schalter_und_sicherung(version):
    *_, vd = version
    versionen.manifest_schreiben(vd, {"modell": "schranke", "version": 1, "status": "abnahme", "neu": True},
                                 ueberschreiben=True, grund="Prüfung neu")
    assert versionen.manifest_lesen(vd)["neu"] is True
    s = [e for e in papierkorb.liste() if e["art"] == "sicherung"]
    assert len(s) == 1 and s[0]["grund"] == "Prüfung neu" and s[0]["version"] == 1
    kopie = papierkorb.wurzel() / s[0]["eintrag"] / "inhalt"
    assert json.loads((kopie / "manifest.json").read_text())["von"] == "XY1"
    assert (kopie / "modell.glb").read_bytes() == b"glb0" * 100
    assert not _schreibbar(vd / "modell.glb")
    assert papierkorb.endgueltig_leeren(s[0]["eintrag"]) == 1     # Sicherung lässt sich wegräumen


def test_abgenommene_version_ist_eingefroren(version):
    *_, vd = version
    versionen.manifest_aendern(vd, status="abgenommen")
    with pytest.raises(versionen.VersionGeschuetzt):
        versionen.manifest_schreiben(vd, {}, ueberschreiben=True, grund="x")
    with pytest.raises(versionsschutz.VersionGeschuetzt):
        versionsschutz.ersetzen_vorbereiten(vd, "x")
    from core.dienste import schaden
    with pytest.raises(versionsschutz.VersionGeschuetzt):
        schaden.json_schreiben(vd / "beilagen" / "zustaende.json", {"zustaende": [1]})
    assert json.loads((vd / "beilagen" / "zustaende.json").read_text()) == {"zustaende": []}
    assert papierkorb.liste() == []


def test_ersetzen_vorbereiten_mit_sicherung(version):
    """Der einzige erlaubte Weg, eine eigene, nicht abgenommene Version neu zu befüllen."""
    *_, vd = version
    with pytest.raises(ValueError):
        versionsschutz.ersetzen_vorbereiten(vd, "")
    meta = versionsschutz.ersetzen_vorbereiten(vd, "Neubau v1")
    assert meta["art"] == "sicherung" and not (vd / "manifest.json").exists()
    assert _schreibbar(vd / "modell.glb")
    shutil.copy(vd.parent.parent / "modell.json", vd / "modell.glb")      # neu befüllen klappt jetzt
    versionen.manifest_schreiben(vd, {"modell": "schranke", "version": 1, "status": "abnahme"})
    assert not _schreibbar(vd / "modell.glb")
    assert (papierkorb.wurzel() / meta["eintrag"] / "inhalt" / "modell.glb").read_bytes() == b"glb0" * 100
    assert versionsschutz.ersetzen_vorbereiten(projekte.neue_version(*version[:3])[1], "leer") is None


def test_unfertige_entfernen_laesst_abgelegte_stehen(version):
    pid, b, m, n, vd = version
    assert versionsschutz.nur_unfertige_entfernen(vd) is False
    assert (vd / "modell.glb").is_file()
    _, v2 = projekte.neue_version(pid, b, m)
    (v2 / "modell.glb").write_bytes(b"halb")
    assert versionsschutz.nur_unfertige_entfernen(v2) is True and not v2.exists()


# ------------------------------------------------------------------------------------------------- Nachträge
def test_beilage_nachtrag_zieht_pruefsumme_nach(version):
    *_, vd = version
    from core.dienste import schaden
    neu = {"zustaende": [{"name": "intakt"}]}
    schaden.json_schreiben(vd / "beilagen" / "zustaende.json", neu)
    p = vd / "beilagen" / "zustaende.json"
    assert json.loads(p.read_text()) == neu and not _schreibbar(p)
    man = versionen.manifest_lesen(vd)
    assert man["dateien"]["beilagen/zustaende.json"] == d.sha256_datei(p)
    assert man["nachtraege"][-1]["datei"] == "beilagen/zustaende.json"
    assert versionsschutz.pruefen(vd) == []


def test_grundriss_speichern_und_draufsicht_als_nachtrag(version, monkeypatch):
    *_, vd = version
    from core.dienste import grundriss
    monkeypatch.setattr(grundriss, "schema_pruefen", lambda g: {"ok": True, "fehler": []})
    monkeypatch.setattr(grundriss, "normalisieren", lambda g: g)
    ziel = grundriss.schreiben(vd, {"format": 1, "geschosse": []})
    assert not _schreibbar(ziel)
    grundriss.schreiben(vd, {"format": 1, "geschosse": [], "zweiter": True})      # zweites Speichern klappt
    assert json.loads(ziel.read_text())["zweiter"] is True
    with versionsschutz.nachtrag(vd / "vorschau" / "grundriss.png"):
        (vd / "vorschau" / "grundriss.png").write_bytes(b"png1")
    with versionsschutz.nachtrag(vd / "vorschau" / "grundriss.png"):
        (vd / "vorschau" / "grundriss.png").write_bytes(b"png2")
    assert (vd / "vorschau" / "grundriss.png").read_bytes() == b"png2"
    assert not _schreibbar(vd / "vorschau" / "grundriss.png")


def test_nachtrag_ohne_manifest_laeuft_durch(version):
    pid, b, m, *_ = version
    _, v2 = projekte.neue_version(pid, b, m)
    from core.dienste import schaden
    p = schaden.json_schreiben(v2 / "beilagen" / "zustaende.json", {"zustaende": []})
    p.write_text("{}")                                # während der Ablage frei beschreibbar
    assert _schreibbar(p)


def test_nachtrag_fehler_schuetzt_wieder(version):
    *_, vd = version
    p = vd / "beilagen" / "zustaende.json"
    with pytest.raises(RuntimeError):
        with versionsschutz.nachtrag(p):
            raise RuntimeError("kaputt")
    assert not _schreibbar(p)
    assert "nachtraege" not in versionen.manifest_lesen(vd)


# ------------------------------------------------------------------------------------------------- Prüfung
def _punkte(vd):
    pid = vd.parents[4].name                          # …/projekte/<pid>/bereiche/<b>/<m>/versionen/v<n>
    return [x for x in versionen.pruefliste(pid, None, vd) if x["punkt"] == "Version vollständig"]


def test_pruefung_unauffaellig(version):
    *_, vd = version
    assert versionsschutz.pruefen(vd) == [] and _punkte(vd) == []


def test_pruefung_version_leer_aber_manifest(version):
    """Nachgestellt: der Zweig „eigene letzte Version wiederverwenden“ löscht alles außer den Wünschen."""
    *_, vd = version
    man = (vd / "manifest.json").read_text()
    for f in vd.iterdir():                            # Löschen geht trotz Schreibschutz (Ordner beschreibbar)
        if f.name != "markierungen.json":
            shutil.rmtree(f) if f.is_dir() else f.unlink()
    (vd / "vorschau").mkdir()
    pr = versionsschutz.pruefen(vd)
    assert any("ohne Manifest" in t for t in pr)                  # Inhalt weg, nur Wünsche übrig
    (vd / "manifest.json").write_text(man)
    pr = versionsschutz.pruefen(vd)
    assert any("Version leer, aber Manifest vorhanden" in t for t in pr)
    assert any("fehlt: modell.glb, beilagen/zustaende.json" in t for t in pr)
    p = _punkte(vd)
    assert p and p[0]["ok"] is False


def test_pruefung_geaendert(version):
    *_, vd = version
    p = vd / "modell.glb"
    os.chmod(p, 0o644)
    p.write_bytes(b"anders")
    assert any("Prüfsumme" in t and "modell.glb" in t for t in versionsschutz.pruefen(vd))


def test_neue_version_bleibt_frei_bis_zum_manifest(version):
    pid, b, m, *_ = version
    n, v2 = projekte.neue_version(pid, b, m)
    (v2 / "modell.glb").write_bytes(b"1")
    (v2 / "modell.glb").write_bytes(b"2")             # mehrfach schreiben während der Ablage
    assert versionsschutz.pruefen(v2) == []
    versionen.manifest_schreiben(v2, {"modell": m, "version": n})
    assert not _schreibbar(v2 / "modell.glb")


def test_manifest_fortschreiben_bleibt_erlaubt(version):
    """Ältere Ablage-Skripte schreiben das Manifest zweimal (erst Grunddaten, dann Prüfergebnis) – das bleibt erlaubt."""
    pid, b, m, *_ = version
    n, v2 = projekte.neue_version(pid, b, m)
    (v2 / "modell.glb").write_bytes(b"x")
    man = {"modell": m, "version": n, "erstellt": d.jetzt(), "status": "abnahme"}
    versionen.manifest_schreiben(v2, man)
    from core.dienste import schaden
    schaden.json_schreiben(v2 / "beilagen" / "zustaende.json", {"zustaende": []})   # neue Beilage nach dem Manifest
    man = versionen.manifest_lesen(v2)
    man["pruefung"] = {"ok": True}
    versionen.manifest_schreiben(v2, man)
    assert versionen.manifest_lesen(v2)["pruefung"] == {"ok": True}
    assert not _schreibbar(v2 / "beilagen" / "zustaende.json")
    with pytest.raises(versionen.VersionGeschuetzt):      # neues Manifest (neuer Zeitstempel) dagegen nicht
        versionen.manifest_schreiben(v2, {**man, "erstellt": "2099-01-01T00:00:00+01:00"})
    with pytest.raises(versionen.VersionGeschuetzt):      # andere Versionsnummer auch nicht
        versionen.manifest_schreiben(v2, {**man, "version": n + 1})
