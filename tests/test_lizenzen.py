"""Lizenzhinweise: weisen deutlich hin, sperren aber nie etwas."""
import json

from core.dienste import import_dateien, lieferung, lizenzen, projekte, versionen
from tests.test_gui import fenster, png, warte, ws  # noqa: F401  (Fixtures)
from tests.test_kern import _modell_mit_version


def test_lizenz_kunde():
    for a in lizenzen.ARTEN:
        i = lizenzen.info(a)
        assert i["stufe"] in ("ok", "hinweis", "warnung") and i["kurz"] and i["text"]
    assert lizenzen.info("eigen")["ok"] and lizenzen.info("CC0")["ok"]
    assert lizenzen.info("CC-BY")["stufe"] == "hinweis" and "Namensnennung" in lizenzen.info("CC-BY")["text"]
    assert "gleiche" in lizenzen.info("CC-BY-SA")["text"].lower() or "derselben" in lizenzen.info("CC-BY-SA")["text"]
    assert lizenzen.info("CC-BY-NC")["stufe"] == "warnung" and "kommerziell" in lizenzen.info("CC-BY-NC")["text"]
    nd = lizenzen.info("CC-BY-ND")
    assert nd["stufe"] == "warnung" and "Kneten" in nd["text"]
    assert lizenzen.info("unbekannt")["art"] == "unklar" and lizenzen.info("unklar")["stufe"] == "warnung"
    assert lizenzen.info("cc-by-nc")["art"] == "CC-BY-NC"
    assert lizenzen.info("Quatsch-Lizenz")["stufe"] == "warnung"
    assert lizenzen.ampel("ok") is True and lizenzen.ampel("hinweis") is None and lizenzen.ampel("warnung") is False


def test_dino_hinweis_im_manifest():
    z = lizenzen.zusammenfassung({"art": "eigen", "hinweise": ["DINOv3-Lizenz (Meta) für Erzeugung genutzt"]})
    assert z["stufe"] == "hinweis" and "DINOv3" in z["text"]


def test_pruefliste_lizenzpunkt_sperrt_nichts(tmp_path):
    pid, b, m, n, vp = _modell_mit_version(tmp_path, lizenz="CC-BY-NC")
    p = [x for x in versionen.pruefliste(pid, None, vp) if x["punkt"] == "Lizenz gesetzt"][0]
    assert p["ok"] is False and p["stufe"] == "warnung" and "kommerziell" in p["text"]
    # Abnahme/Lieferung gehen trotzdem
    versionen.manifest_aendern(vp, status="abgenommen")
    z = lieferung.bereitstellen(pid, b, m, n)
    assert (z / "modell.glb").is_file()
    pid, b, m, n, vp = _modell_mit_version(tmp_path, lizenz="CC0")
    p = [x for x in versionen.pruefliste(pid, None, vp) if x["punkt"] == "Lizenz gesetzt"][0]
    assert p["ok"] is True


def test_pruefliste_nimmt_quellenlizenz_mit(tmp_path):
    pid, b, m, n, vp = _modell_mit_version(tmp_path, lizenz="eigen")
    f = tmp_path / "x.glb"
    f.write_bytes(b"x")
    import_dateien.importieren(pid, b, m, f, "fremd_asset", "m", "Netz", "CC-BY-ND", "Anna", "http://x.de")
    p = [x for x in versionen.pruefliste(pid, None, vp) if x["punkt"] == "Lizenz gesetzt"][0]
    assert p["ok"] is False and "ND" in p["text"]
    q = json.loads((projekte.modell_pfad(pid, b, m) / "quellen" / "quellen.json").read_text())
    assert q[0]["urheber"] == "Anna" and q[0]["quelle_url"] == "http://x.de"


def test_credits_namensnennung(tmp_path):
    pid, b, m, n, vp = _modell_mit_version(tmp_path, lizenz="CC-BY-NC-ND")
    versionen.manifest_aendern(vp, status="abgenommen",
                               lizenz={"art": "CC-BY-NC-ND", "hinweise": ["von Sketchfab"], "urheber": "Max Muster",
                                       "quelle_url": "https://example.org/turm"})
    lieferung.bereitstellen(pid, b, m, n)
    t = (projekte.projekt_pfad(pid) / "CREDITS.md").read_text(encoding="utf-8")
    for teil in ("turm v1", "CC-BY-NC-ND", "Max Muster", "https://example.org/turm", "von Sketchfab",
                 "kommerziell", "Veränderung"):
        assert teil in t, teil
    lieferung.bereitstellen(pid, b, m, n)
    assert t == (projekte.projekt_pfad(pid) / "CREDITS.md").read_text(encoding="utf-8")   # doppelt: kein Doppeleintrag


def test_import_dialog_lizenzhinweis(fenster, ws):  # noqa: F811
    from app.ui.dialoge import ImportDialog
    p = projekte.anlegen("Liz", "dateien")
    b = projekte.bereich_anlegen(p["id"], "Umgebung")
    projekte.modell_anlegen(p["id"], b, "Baum")
    fenster.kontext.setze_projekt(p["id"])
    d = ImportDialog(fenster, fenster.kontext, [str(png(ws / "wald.png"))])
    d.show()
    assert not d.liz_hinweis.isVisible() and not d.liz_felder.isVisible()      # „eigen“: nichts anzeigen
    cl = d.tab.cellWidget(0, 3)
    assert cl.findText("CC-BY-ND") >= 0 and cl.findText("CC-BY-NC-SA") >= 0
    cl.setCurrentText("CC-BY-NC")
    assert d.liz_hinweis.isVisible() and "kommerziell" in d.liz_hinweis.text()
    assert d.liz_felder.isVisible()
    assert "gesperrt" not in "".join(w.text() for w in d.findChildren(type(d.liz_hinweis)))
    d.liz_urheber.setText("Eva")
    d.liz_quelle.setText("https://x.de/a")
    d.grab().save("/tmp/liz1_import_ccbync.png")
    d.c_mod.setCurrentIndex(0)
    d._los()
    q = projekte.modell_pfad(p["id"], b, "baum") / "quellen" / "quellen.json"
    assert warte(lambda: q.is_file(), 5)
    e = json.loads(q.read_text())[0]
    assert e["lizenz"] == "CC-BY-NC" and e["urheber"] == "Eva" and e["quelle_url"] == "https://x.de/a"


def test_fuer_version_uebernimmt_quellenlizenz(tmp_path):
    from core.dienste import lizenzen
    (tmp_path / "quellen").mkdir()
    (tmp_path / "quellen" / "quellen.json").write_text(
        '[{"datei": "foto.png", "lizenz": "cc-by-nc", "urheber": "Anna", "quelle_url": "https://x.example"}]', encoding="utf-8")
    b = lizenzen.fuer_version(tmp_path, ["quellen/foto.png"], ["DINOv3"])
    assert b["art"] == "CC-BY-NC" and b["urheber"] == "Anna" and b["quelle_url"] == "https://x.example"
    assert b["hinweise"] == ["DINOv3"]
    assert lizenzen.fuer_version(tmp_path, ["anderes.png"])["art"] == "eigen"


def test_lieferung_schliesst_zurueckgegebenen_auftrag_ab(tmp_path):
    from core.dienste import auftraege
    pid, b, m, n, vp = _modell_mit_version(tmp_path, lizenz="eigen")
    a = auftraege.anlegen(pid, {"titel": "Segment", "bereich": b, "modell": m})
    auftraege.status_setzen(pid, a["id"], "abnahme")
    auftraege.status_setzen(pid, a["id"], "zurueck", "nochmal")
    versionen.manifest_aendern(vp, status="abgenommen")
    lieferung.bereitstellen(pid, b, m, n)
    assert auftraege.lade(pid, a["id"])["status"] == "bereitgestellt"


def test_lieferung_nimmt_detailstufen_mit(tmp_path):
    pid, b, m, n, vp = _modell_mit_version(tmp_path, lizenz="eigen")
    for name in ("modell_lod1.glb", "modell_jung.glb", "ki_vorlage_s42.glb"):
        (vp / name).write_bytes((vp / "modell.glb").read_bytes())
    versionen.manifest_aendern(vp, status="abgenommen")
    ziel = lieferung.bereitstellen(pid, b, m, n)
    assert (ziel / "modell_lod1.glb").is_file() and (ziel / "modell_jung.glb").is_file()
    assert not (ziel / "ki_vorlage_s42.glb").exists()
    summen = (ziel / "pruefsummen.sha256").read_text()
    assert "modell_lod1.glb" in summen and "modell_jung.glb" in summen


def test_lieferung_nimmt_beilagen_mit(tmp_path):
    pid, b, m, n, vp = _modell_mit_version(tmp_path, lizenz="eigen")
    (vp / "beilagen").mkdir()
    (vp / "beilagen" / "nachruecken.json").write_text("{}")
    (vp / "teile.json").write_text("{}")
    versionen.manifest_aendern(vp, status="abgenommen")
    ziel = lieferung.bereitstellen(pid, b, m, n)
    assert (ziel / "beilagen" / "nachruecken.json").is_file()
    assert not (ziel / "teile.json").exists()
    assert "beilagen/nachruecken.json" in (ziel / "pruefsummen.sha256").read_text()
