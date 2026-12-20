"""Gemeinsame Entscheidungslogik für „3D-Ansicht“ und „Entscheiden“: Abnehmen, Nachbessern, Verwerfen.

Beide Ansichten rufen diese Funktionen auf, damit Rückfragen und Statuswechsel überall gleich sind.
Abnehmen geht nur hier in der Oberfläche (nie per KI/MCP).

``bestaetigen(titel, text, ja, nein)`` fragt nach (True = Ja), ``meld(text, ok)`` zeigt eine Meldung an.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QMessageBox

from app import kern, kneten, protokoll
from app.kontext import Kontext


class ZielKontext:
    """Kontext-Stellvertreter für ein bestimmtes Modell/eine Version, ohne die Auswahl der Oberfläche zu ändern."""

    modell_dir = Kontext.modell_dir
    version_dir = Kontext.version_dir

    def __init__(self, kontext, bereich: str, modell: str, version):
        self._k = kontext
        self.projekt, self.bereich, self.modell, self.version = kontext.projekt, bereich, modell, version

    def __getattr__(self, name):
        return getattr(self._k, name)

    def budgets(self) -> dict:
        return self._k.budgets()


def zu_ziel(kontext, bereich=None, modell=None, version=None) -> ZielKontext:
    return ZielKontext(kontext, kontext.bereich if bereich is None else bereich,
                       kontext.modell if modell is None else modell, kontext.version if version is None else version)


def frage(parent, titel: str, text: str, ja: str, nein: str = "Abbrechen") -> bool:
    """Rückfrage-Fenster; Standard ist immer „Nein“."""
    m = QMessageBox(parent)
    m.setWindowTitle(titel)
    m.setText(text)
    m.setIcon(QMessageBox.Question)
    b_ja = m.addButton(ja, QMessageBox.AcceptRole)
    b_nein = m.addButton(nein, QMessageBox.RejectRole)
    m.setDefaultButton(b_nein)
    m.exec()
    return m.clickedButton() is b_ja


# Zustände, in denen eine Version auf Timos Urteil wartet bzw. schon entschieden ist
WARTET = ("abnahme", "neu")
ENTSCHIEDEN = ("abgenommen", "zurueck")


# ---------------------------------------------------------------------------------------------- Warteschlange (eine Reihenfolge für alle Ansichten)
def _ansicht_nr(p: Path):
    """Sortierschlüssel: ansicht_2 vor ansicht_10 (natürliche Reihenfolge)."""
    import re
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p.name)]


def versionen_uebersicht(kontext, mit_verworfen=False) -> list[dict]:
    """Je Modell die neueste Version mit Stand: [{bereich, bereich_name, modell, name, version, status, vorschau, quelle, modell_status}]."""
    out = []
    if not kontext.projekt:
        return out
    for b in kontext.baum().get("bereiche", []):
        for m in b.get("modelle", []):
            vs = m.get("versionen") or []
            if not vs or (m.get("status") == "verworfen" and not mit_verworfen):
                continue
            ok, md = kern.rufe("projekte.modell_pfad", kontext.projekt, b["id"], m["id"])
            if not ok:
                continue
            vd = md / "versionen" / f"v{vs[-1]}"
            man = kern.wert("versionen.manifest_lesen", vd, standard={})
            vorschau = sorted((vd / "vorschau").glob("*.png"), key=_ansicht_nr) if (vd / "vorschau").is_dir() else []
            out.append({"bereich": b["id"], "bereich_name": b["name"], "modell": m["id"], "name": m["name"],
                        "version": vs[-1], "status": man.get("status", ""), "vorschau": vorschau[0] if vorschau else None, "vorschauen": vorschau,
                        "quelle": quellbild(md, man), "modell_status": m.get("status", "")})
    return out


def wartende_versionen(kontext) -> list[dict]:
    return [v for v in versionen_uebersicht(kontext) if v["status"] in WARTET]


def nachbar(liste: list[dict], bereich: str, modell: str, schritt: int = 1) -> dict | None:
    """Das Modell ``schritt`` Plätze weiter in der Warteschlange (rundum), ohne das gegebene selbst; None, wenn es kein anderes gibt."""
    andere = [v for v in liste if (v["bereich"], v["modell"]) != (bereich, modell)]
    if not andere:
        return None
    keys = [(v["bereich"], v["modell"]) for v in liste]
    if (bereich, modell) not in keys:
        return andere[0] if schritt > 0 else andere[-1]
    i = keys.index((bereich, modell))
    return liste[(i + schritt) % len(liste)]


def fortschritt(kontext) -> tuple[int, int]:
    """(entschieden, gesamt): abgenommen, zurückgegeben oder verworfen zählt als entschieden."""
    alle = versionen_uebersicht(kontext, mit_verworfen=True)
    fertig = sum(1 for v in alle if v["modell_status"] == "verworfen" or v["status"] in ENTSCHIEDEN)
    wartend = sum(1 for v in alle if v["modell_status"] != "verworfen" and v["status"] in WARTET)
    return fertig, fertig + wartend




# ---------------------------------------------------------------------------------------------- Wünsche
def offene_markierungen(vd: Path | None) -> list[dict]:
    if vd is None:
        return []
    return [m for m in kern.wert("versionen.markierungen_lesen", vd, standard=[]) if not m.get("erledigt")]


def anmerkung(vd: Path | None) -> str:
    if vd is None:
        return ""
    return (kern.wert("versionen.manifest_lesen", vd, standard={}).get("anmerkung") or "").strip()


def wunsch_anzahl(vd: Path | None, frei: str | None = None, marken: list | None = None) -> int:
    """Offene Markierungen + 1, falls eine freie Anmerkung geschrieben ist. ``frei``/``marken`` überschreiben den Stand auf der Platte."""
    offen = [m for m in (marken if marken is not None else offene_markierungen(vd)) if not m.get("erledigt")]
    frei = anmerkung(vd) if frei is None else frei.strip()
    return len(offen) + (1 if frei else 0)


def wunsch_text(vd: Path | None, frei: str | None = None, marken: list | None = None) -> str:
    offen = [m for m in (marken if marken is not None else offene_markierungen(vd)) if not m.get("erledigt")]
    teile = [f"{m['nr']}) {m['text']}" for m in offen]
    frei = anmerkung(vd) if frei is None else frei.strip()
    if frei:
        teile.append(frei)
    return "; ".join(teile)


def auftrag_zum_modell(k):
    """Neuester nicht verworfener Auftrag zu diesem Modell."""
    if not k.projekt:
        return None
    for a in reversed(kern.wert("auftraege.liste", k.projekt, standard=[])):
        if a.get("modell") == k.modell and a.get("status") != "verworfen":
            return a
    return None


# ---------------------------------------------------------------------------------------------- Entscheidungen
def abnehmen(k, bestaetigen, meld, wuensche: int, notiz: str = "") -> bool:
    """„Passt so“: fragt bei offenen Wünschen nach, setzt abgenommen und stellt bereit."""
    vd = k.version_dir()
    if vd is None:
        return False
    if wuensche:
        wort = "1 offenen Wunsch" if wuensche == 1 else f"{wuensche} offene Wünsche"
        if not bestaetigen("Noch offene Wünsche", f"Du hast noch {wort}. Trotzdem abnehmen?", "Trotzdem abnehmen", "Nein, zurück"):
            return False
    vorher = kern.wert("versionen.manifest_lesen", vd, standard={}).get("status", "abnahme")
    notiz = notiz.strip()
    ok, w = kern.rufe("versionen.manifest_aendern", vd, status="abgenommen", **({"anmerkung": notiz} if notiz else {}))
    if not ok:
        meld("Konnte nicht abnehmen: " + str(w), False)
        return False
    ok, p = kern.rufe("lieferung.bereitstellen", k.projekt, k.bereich, k.modell, k.version)
    if not ok:
        kern.rufe("versionen.manifest_aendern", vd, status=vorher)
        meld(f"Abnehmen hat nicht geklappt: {p}", False)
        return False
    protokoll.log(f"Abgenommen {k.projekt}/{k.modell} v{k.version}")
    k.aktualisieren()
    meld(f"Abgenommen. Das Paket liegt in „{p.name}“.", True)
    return True


def zuruecknehmen(k, bestaetigen, meld) -> bool:
    if k.version_dir() is None:
        return False
    if not bestaetigen("Abnahme zurücknehmen", "Soll die Abnahme zurückgenommen werden? Das fertige Paket wird wieder entfernt.",
                       "Ja, zurücknehmen"):
        return False
    ok, w = kern.rufe("lieferung.zuruecknehmen", k.projekt, k.bereich, k.modell, k.version)
    if not ok:
        meld(f"Ging nicht: {w}", False)
        return False
    protokoll.log(f"Abnahme zurückgenommen {k.projekt}/{k.modell} v{k.version}")
    k.aktualisieren()
    meld("Die Abnahme ist zurückgenommen – das Modell wartet wieder auf dein Urteil.", True)
    return True


def verwerfen(k, bestaetigen, meld, notiz: str = "") -> bool:
    if k.version_dir() is None:
        return False
    if not bestaetigen("Verwerfen", "Dieses Modell wirklich verwerfen? Du kannst es später wieder aufnehmen.", "Ja, verwerfen"):
        return False
    kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, {"status": "verworfen"})
    a = auftrag_zum_modell(k)
    if a:
        kern.rufe("auftraege.status_setzen", k.projekt, a["id"], "verworfen", notiz.strip() or "in der 3D-Ansicht verworfen")
    k.aktualisieren()
    meld("Verworfen.", True)
    return True


def wieder_aufnehmen(k, meld):
    kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, {"status": "abnahme"})
    for a in reversed(kern.wert("auftraege.liste", k.projekt, standard=[])):
        if a.get("modell") == k.modell and a.get("status") == "verworfen":
            kern.rufe("auftraege.status_setzen", k.projekt, a["id"], "abnahme", "wieder aufgenommen")
            break
    k.aktualisieren()
    meld("Wieder aufgenommen.", True)


def ki_beauftragen(k, meld, text: str) -> bool:
    """Schickt die Wünsche als Auftrag an die KI-Session (Status „zurück“ bzw. neuer Auftrag im Eingang)."""
    vd = k.version_dir()
    if vd is None:
        return False
    if not text:
        meld("Schreib erst auf, was besser werden soll: eine Markierung am Modell oder eine Anmerkung.", False)
        return False
    kern.rufe("versionen.manifest_aendern", vd, status="zurueck", anmerkung=text)
    kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, {"status": "zurueck"})
    a = auftrag_zum_modell(k)
    if a:
        kern.rufe("auftraege.status_setzen", k.projekt, a["id"], "zurueck", text)
        aid = a["id"]
    else:
        mj = kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={})
        ok, neu = kern.rufe("auftraege.anlegen", k.projekt, {
            "titel": mj.get("name", k.modell), "bereich": k.bereich, "modell": k.modell, "weg": "ki",
            "absender": "timo", "beschreibung": text, "masse": []})
        if not ok:
            meld(f"Ging nicht: {neu}", False)
            return False
        aid = neu["id"]
    protokoll.log(f"Nachbessern per KI: {k.projekt}/{aid}")
    k.aktualisieren()
    meld(f"Zurückgegeben. Sag deiner KI-Session: „Prüf den Auftrag {aid} im Projekt {k.projekt_name()}“.", True)
    return True


def neu_kneten(k, meld, text: str) -> bool:
    """Reiht einen neuen Knetlauf mit den Wünschen ein (Eingabebild der Version, sonst das erste Quellbild)."""
    vd = k.version_dir()
    if vd is None:
        meld("Bitte zuerst ein Modell mit Version wählen.", False)
        return False
    text = ("Änderungswünsche: " + text) if text else ""
    man = kern.wert("versionen.manifest_lesen", vd, standard={})
    bild = quellbild(k.modell_dir(), man)
    if bild is None:
        meld("Kein Eingabebild gefunden – bitte in der Werkstatt eines hinzufügen.", False)
        return False
    ok, m = kneten.einreihen(k, bild, 1024, k.budgets().get(k.bereich), 1, text)
    meld(m + (" Die neue Version erscheint hier, sobald sie fertig ist." if ok else ""), ok)
    return ok


def quellbild(md: Path | None, man: dict | None = None) -> Path | None:
    """Das Bild, aus dem die Version geknetet wurde (Eingabe laut Manifest, sonst erstes Quellbild des Modells)."""
    if md is None:
        return None
    for e in reversed((man or {}).get("eingaben", []) or []):
        p = md / e
        if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
            return p
    q = md / "quellen"
    if q.is_dir():
        for p in sorted(q.iterdir()):
            if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
                return p
    return None


def baue_nachbessern_menue(parent, neu_kneten_cb, ki_cb):
    """Menü „Nachbessern“ mit den zwei Wegen. Gibt (Menü, Knopf neu kneten, Knopf KI) zurück."""
    from PySide6.QtWidgets import QMenu, QWidgetAction
    from app.ui.panel_stil import AktionsKnopf
    menue = QMenu(parent)
    b_neu = AktionsKnopf("🖐️", "Jetzt neu kneten mit meinen Wünschen", "Das Programm knetet sofort eine neue Version.", neu_kneten_cb)
    b_ki = AktionsKnopf("🤖", "KI-Assistent beauftragen", "Deine KI-Session bekommt die Wünsche als Auftrag.", ki_cb)
    for b in (b_neu, b_ki):
        b.setFixedWidth(350)
        b.clicked.connect(menue.close)
        wa = QWidgetAction(menue)
        wa.setDefaultWidget(b)
        menue.addAction(wa)
    return menue, b_neu, b_ki
