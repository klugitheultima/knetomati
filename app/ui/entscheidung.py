"""Gemeinsame Entscheidungslogik für „3D-Ansicht“ und „Entscheiden“: Abnehmen, Nachbessern, Verwerfen.

Beide Ansichten rufen diese Funktionen auf, damit Rückfragen und Statuswechsel überall gleich sind.
Abnehmen geht nur hier in der Oberfläche (nie per KI/MCP).

``bestaetigen(titel, text, ja, nein)`` fragt nach (True = Ja), ``meld(text, ok)`` zeigt eine Meldung an.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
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


def bilder_der_version(vd: Path) -> list[Path]:
    """Vorschaubilder einer Version: die Ansichten, an zweiter Stelle das Bild der ausgefahrenen Stellung (falls es eins gibt –
    aus ``vorschau/zustand_*.png`` oder dem Zustands-Cache der Werkstatt, siehe core.dienste.zustaende)."""
    vor = sorted((vd / "vorschau").glob("*.png"), key=_ansicht_nr) if (vd / "vorschau").is_dir() else []
    zb = kern.wert("zustaende.vorschau_bilder", vd, standard=[]) or []
    ansichten = [x for x in vor if x not in zb]
    return ansichten[:1] + list(zb) + ansichten[1:]


def ist_zustandsbild(pfad) -> bool:
    n = Path(pfad).name if pfad else ""
    return n.startswith("zustand_") or "__" in n


_UEBERSICHT: dict = {}                     # CH1: (Projekt, mit_verworfen) -> (Schlüssel aus Dateiständen, Ergebnis)


def _stand(p: Path):
    try:
        st = os.stat(p)
        return (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        return None


def versionen_uebersicht(kontext, mit_verworfen=False) -> list[dict]:
    """Je Modell die neueste Version mit Stand: [{bereich, bereich_name, modell, name, version, status, vorschau, quelle, modell_status}].

    CH1: wird gemerkt. Der Schlüssel besteht aus dem Projektbaum und den Ständen (Zeit, Größe, inode) von Manifest,
    Vorschau-Ordner, GLB, Modell-/Quellordner und Zustands-Cache – das kostet nur ``stat``-Aufrufe statt Manifeste
    lesen und Ordner durchsuchen (vorher ~60 ms je Aufruf, mehrmals je Datenänderung)."""
    if not kontext.projekt:
        return []
    ziele = []
    for b in kontext.baum().get("bereiche", []):
        for m in b.get("modelle", []):
            vs = m.get("versionen") or []
            if not vs or (m.get("status") == "verworfen" and not mit_verworfen):
                continue
            ok, md = kern.rufe("projekte.modell_pfad", kontext.projekt, b["id"], m["id"])
            if ok:
                ziele.append((b, m, vs, md))
    zcache = kern.wert("zustaende.cache_dir", standard=None)
    schl = (tuple((b["id"], b.get("name"), m["id"], m.get("name"), m.get("status"), vs[-1], str(md), _stand(md),
                   _stand(md / "quellen"), *(_stand(md / "versionen" / f"v{vs[-1]}" / x)
                                             for x in ("", "manifest.json", "vorschau", "modell.glb")))
                  for b, m, vs, md in ziele), _stand(zcache) if zcache else None)
    alt = _UEBERSICHT.get((kontext.projekt, mit_verworfen))
    if alt and alt[0] == schl:
        return [dict(v, vorschauen=list(v["vorschauen"])) for v in alt[1]]
    out = []
    for b, m, vs, md in ziele:
        vd = md / "versionen" / f"v{vs[-1]}"
        man = kern.wert("versionen.manifest_lesen", vd, standard={})
        vorschau = bilder_der_version(vd)
        zb = kern.wert("zustaende.vorschau_bilder", vd, standard=[]) or []
        out.append({"bereich": b["id"], "bereich_name": b["name"], "modell": m["id"], "name": m["name"],
                    "version": vs[-1], "status": man.get("status", ""), "vorschau": vorschau[0] if vorschau else None, "vorschauen": vorschau,
                    "zustand_bild": zb[0] if zb else None,
                    "quelle": quellbild(md, man), "modell_status": m.get("status", "")})
    _UEBERSICHT[(kontext.projekt, mit_verworfen)] = (schl, [dict(v, vorschauen=list(v["vorschauen"])) for v in out])
    return out


def ist_weggeschickt(kontext, v: dict) -> bool:
    """Wurde diese Version schon per „Nachbessern“ weggeschickt (neu kneten / Farben / KI)? Dann wartet sie nicht mehr."""
    return (kontext.projekt, v["bereich"], v["modell"], v["version"]) in getattr(kontext, "weggeschickt", ())


def merke_weggeschickt(k):
    """Merkt die Version von ``k`` als weggeschickt (nur für diese Sitzung; eine neue Version wartet wieder)."""
    w = getattr(k, "weggeschickt", None)
    if w is not None and k.version is not None:
        w.add((k.projekt, k.bereich, k.modell, int(k.version)))


def geparkte(kontext) -> dict:
    """PK1: {(bereich, modell): Auftrag} der geparkten Modelle des aktuellen Projekts (siehe auftraege.geparkte_modelle)."""
    if not getattr(kontext, "projekt", None):
        return {}
    return kern.wert("auftraege.geparkte_modelle", kontext.projekt, standard={}) or {}


def ist_geparkt(kontext, v: dict, geparkt: dict | None = None) -> bool:
    """PK1: Ist das Modell geparkt (Timo hat es zur Seite gelegt)? ``geparkt``: schon gelesenes ``geparkte(kontext)``."""
    g = geparkte(kontext) if geparkt is None else geparkt
    return bool(g) and ((v["bereich"], v["modell"]) in g or ("", v["modell"]) in g)


def wartet(kontext, v: dict, geparkt: dict | None = None) -> bool:
    """Wartet die Version auf Timos Urteil? PK1: Geparkte Modelle warten nicht (eigene Gruppe „🅿️ Geparkt“)."""
    return v["status"] in WARTET and v.get("modell_status") != "verworfen" and not ist_weggeschickt(kontext, v) \
        and not ist_geparkt(kontext, v, geparkt)


# Test-Haken für die Rückfrage „Modell ist geparkt – trotzdem senden?“: callable(auftrag) -> "aus" | "behalten" | None
GEPARKT_FRAGE = None


def _geparkt_dialog(a: dict) -> str | None:
    from PySide6.QtWidgets import QApplication
    m = QMessageBox(QApplication.activeWindow())
    m.setWindowTitle("Modell ist geparkt")
    m.setIcon(QMessageBox.Question)
    grund = ((a.get("geparkt") or {}).get("grund") or "").strip()
    m.setText(f"„{a.get('titel') or a.get('modell')}“ ist geparkt – niemand arbeitet daran."
              + (f"\nGrund: {grund}" if grund else "") + "\n\nTrotzdem senden?")
    m.setInformativeText("„▶ Weiterarbeiten und senden“ holt das Modell zurück, die KI bekommt deine Wünsche. "
                         "„Nur notieren“ lässt es geparkt – die Wünsche stehen im Chat, die KI fasst sie nicht an.")
    b_aus = m.addButton("▶ Weiterarbeiten und senden", QMessageBox.AcceptRole)
    b_beh = m.addButton("Nur notieren (bleibt geparkt)", QMessageBox.ActionRole)
    b_nein = m.addButton("Abbrechen", QMessageBox.RejectRole)
    m.setDefaultButton(b_nein)
    m.exec()
    return {id(b_aus): "aus", id(b_beh): "behalten"}.get(id(m.clickedButton()))


def geparkt_rueckfrage(projekt: str | None, bereich: str | None, modell: str | None) -> bool:
    """PK1: Wünsche zu einem geparkten Modell? Fragt nach: weiterarbeiten (ausparken) und senden, nur notieren (bleibt
    geparkt) oder abbrechen. True = senden. Nicht geparkt: True ohne Frage."""
    if not projekt or not modell:
        return True
    a = kern.wert("auftraege.modell_geparkt", projekt, bereich or None, modell, standard=None)
    if not a:
        return True
    wahl = GEPARKT_FRAGE(a) if GEPARKT_FRAGE is not None else _geparkt_dialog(a)
    if wahl is None:
        return False
    if wahl == "aus":
        kern.rufe("auftraege.ausparken", projekt, a["id"])
    return True


def wartende_versionen(kontext) -> list[dict]:
    g = geparkte(kontext)
    return [v for v in versionen_uebersicht(kontext) if wartet(kontext, v, g)]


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
    g = geparkte(kontext)
    alle = [v for v in alle if not ist_geparkt(kontext, v, g)]          # PK1: Geparktes zählt nicht mit
    fertig = sum(1 for v in alle if v["modell_status"] == "verworfen" or v["status"] in ENTSCHIEDEN
                 or (v["status"] in WARTET and ist_weggeschickt(kontext, v)))
    wartend = sum(1 for v in alle if wartet(kontext, v, g))
    return fertig, fertig + wartend




# ---------------------------------------------------------------------------------------------- Wünsche
def traegt_wuensche(man: dict) -> bool:
    """Zählen Markierungen/Anmerkung dieser Version als Wünsche? Bei abgenommenen Versionen sind sie nur Notizen –
    außer bei einer Vorab-Lieferung (VL1): deren Wünsche sind Arbeit für die nächste Version."""
    return man.get("status") != "abgenommen" or (bool(man.get("vorab")) and not man.get("vorab_abgeschlossen"))


def offene_markierungen(vd: Path | None) -> list[dict]:
    if vd is None:
        return []
    return [m for m in kern.wert("versionen.markierungen_lesen", vd, standard=[]) if not m.get("erledigt")]


def anmerkung(vd: Path | None) -> str:
    """Freie Anmerkung einer Version – leer, wenn Timo sie in der Prüfliste als geprüft abgehakt hat."""
    if vd is None:
        return ""
    man = kern.wert("versionen.manifest_lesen", vd, standard={})
    return "" if man.get("anmerkung_geprueft") else (man.get("anmerkung") or "").strip()


def wunsch_anzahl(vd: Path | None, frei: str | None = None, marken: list | None = None) -> int:
    """Offene Markierungen + 1, falls eine freie Anmerkung geschrieben ist. ``frei``/``marken`` überschreiben den Stand auf der Platte."""
    offen = [m for m in (marken if marken is not None else offene_markierungen(vd)) if not m.get("erledigt")]
    frei = anmerkung(vd) if frei is None else frei.strip()
    return len(offen) + (1 if frei else 0)


def _art_vorsatz(arten) -> str:
    from app.ui.aenderung_chips import kurztext
    t = kurztext(arten)
    return f"[{t}] " if t else ""


def ist_allgemein(m: dict) -> bool:
    """Allgemeiner Wunsch ohne Stelle am Modell (neu: ``allgemein: true``; robust auch, wenn nur ``punkt`` fehlt)."""
    return bool(m.get("allgemein")) or not m.get("punkt")


def _ohne_stelle(m: dict) -> str:
    return ("(allgemein, ohne Stelle) " if ist_allgemein(m) else "") + _pose_vorsatz(m)


def _pose_vorsatz(m: dict) -> str:
    """Schadenszustand und Stellung, in denen der Wunsch entstand (Prüfstand bzw. Zustand der 3D-Ansicht), dazu die
    Augenposition, wenn er in der Ego-Kamera entstand."""
    kam = m.get("kamera") or {}
    ego = ""
    if kam.get("ego") and len(kam.get("pos") or []) == 3:
        x, y, z = (f"{float(v):.1f}".replace(".", ",") for v in kam["pos"])
        ego = f"(in der Ego-Ansicht, Auge bei x {x} / y {y} / z {z} m) "
    return _stand_vorsatz(m) + ego


def _stand_vorsatz(m: dict) -> str:
    pose, zustand = m.get("pose"), m.get("zustand")
    if not pose and not zustand:
        return ""
    if (pose or {}).get("quelle") == "pruefstand" or zustand:
        from core.dienste.pruefstand import pose_text
        t = pose_text(pose, zustand)
        return f"(im Prüfstand: {t}) " if t else ""
    return f"(im Zustand {pose.get('name', '?')}) " if pose.get("name") else ""


def _ohne_wiederholung(frei: str, teile: list[str]) -> str:
    """Freie Anmerkung ohne das, was die Markierungen schon sagen. Nach „KI beauftragen“ steht der ganze Wunschtext
    (Markierungen + Anmerkung) in der Anmerkung der Version; ein zweites Abschicken ergab sonst „X; X“."""
    if not frei or not teile:
        return frei
    vorne = "; ".join(teile)
    if frei == vorne or frei in teile:
        return ""
    if frei.startswith(vorne + ";"):
        return frei[len(vorne) + 1:].strip()
    return frei


def frei_ohne_marken(frei: str, marken: list[dict]) -> str:
    """Freie Anmerkung ohne die Teile, die genau einer Markierung der Version entsprechen („1) [Art] Text“ – so schreibt
    „KI beauftragen“ den Wunschtext in die Anmerkung). Was übrig bleibt, ist ein eigener Wunsch."""
    teile = [f"{m['nr']}) {_ohne_stelle(m)}{_art_vorsatz(m.get('arten'))}{m['text']}" for m in marken if m.get("text")]
    frei = _ohne_wiederholung((frei or "").strip(), teile)
    if not frei or not teile:
        return frei
    rest = [t for t in frei.split("; ") if t.strip() not in set(teile)]
    return "; ".join(rest).strip()


def wunsch_text(vd: Path | None, frei: str | None = None, marken: list | None = None) -> str:
    """„1) [Oberfläche & Farbe] Klinge matter; …“ – die Art steht nur davor, wenn sie angegeben ist (alte Markierungen: ohne)."""
    offen = [m for m in (marken if marken is not None else offene_markierungen(vd)) if not m.get("erledigt")]
    teile = [f"{m['nr']}) {_ohne_stelle(m)}{_art_vorsatz(m.get('arten'))}{m['text']}" for m in offen]
    frei = _ohne_wiederholung(anmerkung(vd) if frei is None else frei.strip(), teile)
    if frei:
        teile.append(frei)
    return "; ".join(teile)


def wunsch_arten(vd: Path | None, marken: list | None = None, frei_arten=None) -> list[str]:
    """Alle Änderungsarten der offenen Wünsche (Markierungen + Anmerkung) zusammen – Vorschlag für die Chips beim Nachbessern."""
    from app.ui.aenderung_chips import normal
    offen = [m for m in (marken if marken is not None else offene_markierungen(vd)) if not m.get("erledigt")]
    alle = [a for m in offen for a in normal(m.get("arten"))]
    if frei_arten is None and vd is not None:
        frei_arten = kern.wert("versionen.manifest_lesen", vd, standard={}).get("anmerkung_arten")
    alle += normal(frei_arten)
    return normal(alle)


def modell_wunsch_arten(md: Path | None) -> list[str]:
    """Wie wunsch_arten, aber über alle nicht abgenommenen Versionen eines Modells (für „Entscheiden“)."""
    from app.ui.aenderung_chips import normal
    alle: list[str] = []
    if md is None:
        return alle
    for n in kern.wert("projekte.versionen_liste", md, standard=[]):
        vd = md / "versionen" / f"v{n}"
        man = kern.wert("versionen.manifest_lesen", vd, standard={})
        if not traegt_wuensche(man):
            continue
        alle += wunsch_arten(vd, frei_arten=man.get("anmerkung_arten") if (man.get("anmerkung") or "").strip() else [])
    return normal(alle)


def offene_anmerkungen(md: Path | None) -> list[tuple[int, str]]:
    """Alle noch offenen Wünsche eines Modells über ALLE Versionen: [(Version, Text)] – offene Markierungen und freie Anmerkungen.

    Sichtbar in „Entscheiden“ und im Projektbaum, auch wenn noch nicht „Nachbessern“ geklickt wurde.
    Abgenommene Versionen zählen nicht (ihre Anmerkung ist nur eine Notiz).
    """
    out: list[tuple[int, str]] = []
    if md is None:
        return out
    for n in kern.wert("projekte.versionen_liste", md, standard=[]):
        vd = md / "versionen" / f"v{n}"
        man = kern.wert("versionen.manifest_lesen", vd, standard={})
        if not traegt_wuensche(man):
            continue
        for m in offene_markierungen(vd):
            out.append((n, f"{m.get('nr', '')}) {_ohne_stelle(m)}{_art_vorsatz(m.get('arten'))}{m.get('text', '')}".strip()))
        frei = "" if man.get("anmerkung_geprueft") else (man.get("anmerkung") or "").strip()
        # Nach „KI beauftragen“ steht der ganze Wunschtext (Markierungen + Anmerkung) in der Anmerkung – ohne diesen Abzug
        # zählte jeder Wunsch doppelt („2 Anmerkungen offen“ bei einer einzigen Markierung, UI13).
        frei = frei_ohne_marken(frei, kern.wert("versionen.markierungen_lesen", vd, standard=[]) or [])
        if frei:
            out.append((n, frei))
    return out


# ---------------------------------------------------------------------------------------------- Prüfliste (UI13)
def _kurz(text: str, n: int = 400) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " …"


def _antworten(projekt: str | None, modell: str) -> tuple[list[dict], dict]:
    """Chat zum Modell: (alle Nachrichten, {Nachrichten-ID: [Antworten der KI]})."""
    if not projekt:
        return [], {}
    msgs = kern.wert("chat.lesen", projekt, None, {"modell": modell}, standard=[]) or []
    antw: dict = {}
    for m in msgs:
        if m.get("von") in ("ki", "spiel"):
            ids = m.get("antwort_auf") or []
            for i in ([ids] if isinstance(ids, str) else ids):
                antw.setdefault(i, []).append(m)
    return msgs, antw


def _verlaufsnotiz(msgs: list[dict], nach_version: int, versionen: list[int]) -> str:
    """Was die KI zur nächsten Version geschrieben hat: Statusmeldung „Liegt zur Abnahme … vN“ bzw. KI-Nachricht mit vN."""
    import re
    folgende = [n for n in versionen if n > nach_version]
    if not folgende:
        return ""
    k = folgende[0]
    muster = re.compile(rf"\bv{k}\b")
    for m in msgs:
        b = m.get("bezug") or {}
        if m.get("status") == "abnahme" and (b.get("version") == k or muster.search(m.get("text", ""))):
            text = m.get("text", "")
            return text.split("\n", 1)[1].strip() if "\n" in text else text
    for m in msgs:
        if m.get("von") == "ki" and ((m.get("bezug") or {}).get("version") == k or muster.search(m.get("text", ""))):
            return m.get("text", "")
    return ""


def pruefliste(md: Path | None, version: int | None = None, projekt: str | None = None, mit_aktueller: bool = False) -> list[dict]:
    """Wünsche und Markierungen der Vorversion(en) als Prüfliste – „ist das in der neuen Version umgesetzt?“.

    Quelle sind dieselben Daten wie bei den „offenen Anmerkungen“ (``offene_markierungen``/``anmerkung`` je Version,
    abgenommene Versionen zählen nicht): je Markierung ein Eintrag (auch erledigte), dazu die freie Anmerkung der Version
    (ohne das, was die Markierungen schon sagen). ``version``: die gezeigte Version – nur ältere zählen
    (``mit_aktueller``: auch ihre eigenen, noch nicht abgeschickten Wünsche, Feld ``neu``).

    Eintrag: {version, nr (None = freie Anmerkung), text, arten, allgemein, punkt, kamera, pose, zustand, bild (Pfad|None),
    status offen|umgesetzt|geprueft, antwort (Notiz bzw. Antwort der KI oder Verlaufsnotiz zur nächsten Version),
    antwort_quelle notiz|chat|verlauf|"", neu, vd}."""
    from app.ui.aenderung_chips import normal
    out: list[dict] = []
    if md is None:
        return out
    md = Path(md)
    nummern = kern.wert("projekte.versionen_liste", md, standard=[]) or []
    msgs, antw = _antworten(projekt, md.name)
    for n in nummern:
        if version is not None and (n > version or (n == version and not mit_aktueller)):
            continue
        vd = md / "versionen" / f"v{n}"
        man = kern.wert("versionen.manifest_lesen", vd, standard={})
        if not traegt_wuensche(man) and n != version:
            continue
        notiz_ver = _verlaufsnotiz(msgs, n, nummern)
        marken = kern.wert("versionen.markierungen_lesen", vd, standard=[]) or []
        neu = version is not None and n == version
        for m in marken:
            ich = next((c for c in msgs if c.get("von") == "timo" and (c.get("bezug") or {}).get("version") == n
                        and (c.get("bezug") or {}).get("markierung") == m.get("nr")), None)
            ki = (antw.get(ich["id"]) or []) if ich else []
            if m.get("notiz"):
                antwort, quelle = m["notiz"], "notiz"
            elif ki:
                antwort, quelle = ki[-1].get("text", ""), "chat"
            elif notiz_ver and not neu:
                antwort, quelle = notiz_ver, "verlauf"
            else:
                antwort, quelle = "", ""
            bild = None
            for kand in ([vd / m["bild"]] if m.get("bild") else []) + [vd / WUNSCHBILDER / f"m{m.get('nr')}.png"]:
                if kand.is_file():
                    bild = kand
                    break
            out.append({"version": n, "nr": m.get("nr"), "text": m.get("text", ""), "arten": normal(m.get("arten")),
                        "allgemein": ist_allgemein(m), "punkt": m.get("punkt"), "kamera": m.get("kamera"), "pose": m.get("pose"),
                        "zustand": m.get("zustand"), "bild": bild,
                        "status": "geprueft" if m.get("geprueft") else ("umgesetzt" if m.get("erledigt") else "offen"),
                        "antwort": _kurz(antwort), "antwort_quelle": quelle, "neu": neu, "vd": vd})
        frei = frei_ohne_marken(man.get("anmerkung") or "", marken)
        if frei and traegt_wuensche(man):
            ich = next((c for c in msgs if c.get("von") == "timo" and (c.get("bezug") or {}).get("version") == n
                        and not (c.get("bezug") or {}).get("markierung") and c.get("art") == "wunsch"), None)
            ki = (antw.get(ich["id"]) or []) if ich else []
            antwort, quelle = (ki[-1].get("text", ""), "chat") if ki else ((notiz_ver, "verlauf") if notiz_ver and not neu else ("", ""))
            out.append({"version": n, "nr": None, "text": frei, "arten": normal(man.get("anmerkung_arten")), "allgemein": True,
                        "punkt": None, "kamera": None, "pose": None, "zustand": None, "bild": None,
                        "status": "geprueft" if man.get("anmerkung_geprueft") else "offen",
                        "antwort": _kurz(antwort), "antwort_quelle": quelle, "neu": neu, "vd": vd})
    return out


def pruef_abhaken(eintrag: dict, an: bool = True) -> bool:
    """Prüfliste: Timo hakt einen Eintrag als geprüft ab (bzw. nimmt das zurück). Markierung: ``geprueft``+``erledigt``,
    freie Anmerkung: ``anmerkung_geprueft`` im Manifest. Nur aus der Oberfläche."""
    vd = eintrag.get("vd")
    if vd is None:
        return False
    if eintrag.get("nr") is not None:
        return bool(kern.wert("versionen.markierung_geprueft", vd, eintrag["nr"], bool(an), standard=False))
    ok, _w = kern.rufe("versionen.manifest_aendern", vd, anmerkung_geprueft=bool(an))
    return ok


def pruef_zahlen(liste: list[dict]) -> dict:
    """{offen, umgesetzt, geprueft} einer Prüfliste (ohne die eigenen neuen Wünsche der gezeigten Version)."""
    z = {"offen": 0, "umgesetzt": 0, "geprueft": 0}
    for e in liste:
        if not e.get("neu"):
            z[e["status"]] += 1
    return z


def anmerkungs_chip(anzahl: int) -> str:
    return "" if not anzahl else ("1 Anmerkung offen" if anzahl == 1 else f"{anzahl} Anmerkungen offen")


def auftrag_der_version(k) -> str | None:
    """ID des Auftrags, der die gewählte Version gebaut hat (Manifest bzw. Verlauf), sonst None."""
    if not k.projekt or k.version is None:
        return None
    vd = k.version_dir()
    man = kern.wert("versionen.manifest_lesen", vd, standard={}) if vd is not None else {}
    return kern.wert("auftraege.auftrag_der_version", k.projekt, k.modell, k.version, man, standard=None)


def auftrag_zum_modell(k):
    """DER (führende) Auftrag zu diesem Modell: der neueste offene; ohne offenen der Auftrag der Version (zusammengeführte
    werden bis zu dem verfolgt, in dem sie weiterleben), sonst der neueste nicht verworfene. Siehe auftraege.fuehrender."""
    if not k.projekt or not k.modell:
        return None
    ok, a = kern.rufe("auftraege.fuehrender", k.projekt, k.bereich or None, k.modell, auftrag_der_version(k))
    if ok:
        return a
    for a in reversed(kern.wert("auftraege.liste", k.projekt, standard=[])):   # älterer Kern
        if a.get("modell") == k.modell and a.get("status") != "verworfen":
            return a
    return None


def ki_absender(a: dict | None) -> str:
    """Absender des Auftrags, wenn ihn eine KI-Sitzung (nicht Timo selbst) geschickt hat – sonst ""."""
    if not a:
        return ""
    absender = str(a.get("absender") or "").strip()
    return absender if absender and absender.lower() != "timo" else ""


def lieferung_dir(k) -> Path | None:
    """Ordner der Lieferung dieser Version: <Projekt>/lieferungen/<modell>_vN (auch wenn er noch nicht existiert)."""
    pd = kern.projekt_dir(k.projekt) if k.projekt else None
    if pd is None or not k.modell or k.version is None:
        return None
    return pd / "lieferungen" / f"{k.modell}_v{int(k.version)}"


def uebergabe_notiz(k) -> str:
    """Text für die Zwischenablage nach dem Bereitstellen: Pfad, Version, Kennzahlen, kurze Änderungsliste, Auftrag."""
    from app.ui.aenderung_chips import kurztext
    from app.ui.versionsvergleich import _masse_text, _tausend, kennzahlen, unterschiede
    vd, ziel = k.version_dir(), lieferung_dir(k)
    man = kern.wert("versionen.manifest_lesen", vd, standard={}) if vd is not None else {}
    mj = kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={}) or {}
    name = mj.get("name") or k.modell
    zeilen = [f"Lieferung {ziel.name if ziel else f'{k.modell}_v{k.version}'} – {name} (Version v{k.version}), "
              f"Projekt {k.projekt_name() or k.projekt}"]
    if ziel is not None:
        zeilen.append(f"Pfad: {ziel}")
        zeilen.append(f"Datei: {ziel / 'modell.glb'} (Prüfsummen in pruefsummen.sha256)")
    kz = kennzahlen(vd) if vd is not None and vd.is_dir() else {}
    teile = []
    if kz.get("dreiecke") is not None:
        teile.append(f"{_tausend(kz['dreiecke'])} Dreiecke")
    if kz.get("masse") and len(kz["masse"]) == 3:
        teile.append("Maße " + _masse_text(kz["masse"]))
    if kz.get("teile"):
        teile.append(f"{kz['teile']} Teile" + (f" (+{kz['kollision']} Kollision)" if kz.get("kollision") else ""))
    if kz.get("materialien"):
        teile.append("Materialien: " + ", ".join(str(x) for x in kz["materialien"]))
    if teile:
        zeilen.append("Kennzahlen: " + " · ".join(teile))
    aenderungen = []
    md = k.modell_dir()
    nummern = [n for n in kern.wert("projekte.versionen_liste", md, standard=[]) if n < int(k.version)] if md else []
    vorige = man.get("basis_version") or (nummern[-1] if nummern else None)
    if vorige:
        alt = kern.wert("versionen.manifest_lesen", md / "versionen" / f"v{int(vorige)}", standard={})
        if man.get("nachbessern_arten"):
            aenderungen.append(f"nachgebessert: {kurztext(man['nachbessern_arten'])}")
        wunsch = (alt.get("anmerkung") or "").strip()
        if wunsch:
            aenderungen.append(f"Wunsch zu v{int(vorige)}: {wunsch}")
        aenderungen += [f"gegenüber v{int(vorige)}: {t}" for t in unterschiede(man, alt)]
    else:
        aenderungen.append("erste Version")
    zeilen.append("Änderungen:")
    zeilen += [f"- {t}" for t in aenderungen] or ["- keine messbaren Änderungen"]
    a = auftrag_zum_modell(k)
    if a:
        zeilen.append(f"Auftrag: {a.get('id')}" + (f" (von {a.get('absender')})" if a.get("absender") else ""))
    if man.get("vorab"):                                              # VL1: Lieferhinweis für die Spiel-Session
        zeilen.insert(1, "VORAB: " + (man.get("vorab_hinweis") or "vorläufige Fassung, weitere folgen"))
    zeilen.append("Abholen: MCP-Werkzeug „lieferungen“ oder direkt aus dem Ordner oben.")
    return "\n".join(zeilen)


# ---------------------------------------------------------------------------------------------- Entscheidungen
_runde_erfasst = False                 # RU1: hat der laufende Vorgang sein Urteil schon in die Runde geschrieben?


def runde_urteil(k, urteil: str) -> None:
    """RU1: Urteil in die Bewertungsrunde eintragen (core/dienste/runden.py) – startet sie, falls keine läuft.
    Fehler dort stören die Entscheidung nie (kern.rufe)."""
    global _runde_erfasst
    _runde_erfasst = True
    a = auftrag_zum_modell(k)
    titel = (kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={}) or {}).get("name") or k.modell
    kern.rufe("runden.urteil", k.projekt, urteil, k.bereich, k.modell, k.version, a["id"] if a else None, titel)


@contextmanager
def knopf_arbeitet(knopf_, text: str = "⏳  wird abgenommen …"):
    """AB1: Sofortige Rückmeldung nach dem Klick. Liefert ``an()``: ruft man es (nach einer evtl. Rückfrage), zeigt der
    Knopf ``text``, ist gesperrt, die Maus zeigt „beschäftigt“ – und alles wird sofort gezeichnet. Am Ende des
    ``with``-Blocks ist der Knopf wie vorher."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    zustand = {}

    def an():
        if zustand or knopf_ is None:
            return
        titel = getattr(knopf_, "titel", None)
        unter = getattr(knopf_, "untertext", None)
        zustand.update(titel=titel.text() if titel is not None else knopf_.text(),
                       unter=unter.text() if unter is not None else None, aktiv=knopf_.isEnabled())
        if hasattr(knopf_, "setze_text"):
            knopf_.setze_text(text, "")
        else:
            knopf_.setText(text)
        knopf_.setEnabled(False)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        knopf_.repaint()                                   # jetzt zeichnen, nicht erst nach der Arbeit

    try:
        yield an
    finally:
        if zustand:
            QApplication.restoreOverrideCursor()
            try:
                if hasattr(knopf_, "setze_text"):
                    knopf_.setze_text(zustand["titel"], zustand["unter"] or "")
                else:
                    knopf_.setText(zustand["titel"])
                knopf_.setEnabled(zustand["aktiv"])
            except RuntimeError:                           # Knopf inzwischen gelöscht
                pass


_paket_hg = None


def paket_im_hintergrund(projekt: str, modell: str, version) -> None:
    """AB1: Das ZIP neben der Lieferung (``pakete.nach_bereitstellen``, wirft nie) im Hintergrund bauen – bei großen
    Modellen dauert die Kompression fast eine Sekunde, die beim Abnehmen sonst die Oberfläche anhält."""
    global _paket_hg
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        kern.rufe("pakete.nach_bereitstellen", projekt, modell, version)
        return
    if _paket_hg is None:
        from app.hintergrund import Hintergrund
        _paket_hg = Hintergrund(app)
    _paket_hg.starte(kern.rufe, "pakete.nach_bereitstellen", projekt, modell, version)


def abnehmen(k, bestaetigen, meld, wuensche: int, notiz: str = "", arbeitet=None) -> bool:
    """„Passt so“: fragt bei offenen Wünschen nach, setzt abgenommen und stellt bereit.
    ``arbeitet()`` (z. B. aus ``knopf_arbeitet``) wird nach der Rückfrage aufgerufen, bevor die Arbeit beginnt."""
    vd = k.version_dir()
    if vd is None:
        return False
    if wuensche:
        wort = "1 offenen Wunsch" if wuensche == 1 else f"{wuensche} offene Wünsche"
        if not bestaetigen("Noch offene Wünsche", f"Du hast noch {wort}. Trotzdem abnehmen?", "Trotzdem abnehmen", "Nein, zurück"):
            return False
    if arbeitet is not None:
        arbeitet()
    vorher = kern.wert("versionen.manifest_lesen", vd, standard={}).get("status", "abnahme")
    notiz = notiz.strip()
    ok, w = kern.rufe("versionen.manifest_aendern", vd, status="abgenommen", **({"anmerkung": notiz} if notiz else {}))
    if not ok:
        meld("Konnte nicht abnehmen: " + str(w), False)
        return False
    ok, p = kern.rufe("lieferung.bereitstellen", k.projekt, k.bereich, k.modell, k.version, paket=False)
    if not ok:
        kern.rufe("versionen.manifest_aendern", vd, status=vorher)
        meld(f"Abnehmen hat nicht geklappt: {p}", False)
        return False
    paket_im_hintergrund(k.projekt, k.modell, k.version)
    protokoll.log(f"Abgenommen {k.projekt}/{k.modell} v{k.version}")
    runde_urteil(k, "abgenommen")
    k.aktualisieren()
    meld(f"Abgenommen ✓ – das Paket liegt bereit in „{p.name}“.", True)
    return True


# ---------------------------------------------------------------------------------------------- VL1: vorab liefern
VORAB_KNOPF = "📦  Vorab liefern – weiter verbessern"
VORAB_AKTUALISIEREN = "📦  Vorab-Lieferung aktualisieren"
FERTIG_KNOPF = "✓  Fertig – endgültig liefern"


def vorab_info(k, modell: str | None = None) -> dict | None:
    """Hat das Spiel von diesem Modell gerade eine Vorabfassung? {"version", "lieferung", "hinweis"} oder None."""
    if not getattr(k, "projekt", None) or not (modell or getattr(k, "modell", None)):
        return None
    return kern.wert("lieferung.vorab_stand", k.projekt, modell or k.modell, standard=None)


def ist_vorab_update(k, info: dict | None = None) -> bool:
    """Ist die gezeigte Version eine neue Version eines vorab gelieferten Modells? Dann heißen die Knöpfe
    „📦 Vorab-Lieferung aktualisieren“ und „✓ Fertig – endgültig liefern“."""
    info = vorab_info(k) if info is None else info
    return bool(info) and k.version is not None and int(k.version) != int(info["version"])


def in_arbeit_text(projekt: str, bereich: str, modell: str, auftrag: dict | None = None) -> str:
    """Was gerade mit einem vorab gelieferten Modell passiert: KI-Fortschritt (PG1), sonst der Stand des Auftrags."""
    from app.ui import ki_fortschritt
    e = None
    try:
        e = ki_fortschritt.stand().zum_modell(projekt, bereich, modell)
    except Exception:  # noqa: BLE001 – ohne Beobachter (Tests, kein Qt) einfach ohne Fortschritt
        e = None
    if e:
        return f"{ki_fortschritt.wer_text(e)}: {ki_fortschritt.schritt_text(e)}"
    if auftrag is None:
        auftrag = kern.wert("auftraege.fuehrender", projekt, bereich or None, modell, standard=None)
    st = (auftrag or {}).get("status")
    if st == "vorab":
        return "Wünsche bei der KI" if (auftrag or {}).get("vorab_wuensche") else "wartet auf deine Wünsche"
    return {"zurueck": "Wünsche bei der KI", "in_arbeit": "wird gebaut", "freigegeben": "freigegeben",
            "eingang": "im Eingang", "abnahme": "neue Version wartet auf dich"}.get(st or "", "wartet auf deine Wünsche")


def vorab_zeile(projekt: str, bereich: str, modell: str, info: dict | None, auftrag: dict | None = None) -> str:
    """„Spiel hat v5 (vorab) · in Arbeit: …“ (leer ohne Vorabfassung)."""
    if not info:
        return ""
    return f"Spiel hat v{info['version']} (vorab) · in Arbeit: {in_arbeit_text(projekt, bereich, modell, auftrag)}"


def vorab_liefern(k, bestaetigen, meld, text: str = "", arten=None, wuensche: dict | None = None, arbeitet=None) -> bool:
    """„📦 Vorab liefern – weiter verbessern“ bzw. „📦 Vorab-Lieferung aktualisieren“ (nur Timo, nur in der App).

    Die Version wird abgenommen und geliefert wie bei „Passt so“ (Lieferordner, Prüfsummen, CREDITS, Paket), das Manifest
    trägt ``vorab: true``. Das Modell bleibt offen: Auftrag und Modell stehen auf „vorab“. ``text`` (die Wünsche) geht wie
    beim Nachbessern an die KI (Chat, Runde, Auftrag mit ``vorab_wuensche``); ohne Wünsche ruht die Arbeit, bis Timo
    welche schickt."""
    from app.ui.aenderung_chips import normal
    vd = k.version_dir()
    if vd is None:
        return False
    if arbeitet is not None:
        arbeitet()
    text = (text or "").strip()
    arten = normal(arten)
    man = kern.wert("versionen.manifest_lesen", vd, standard={})
    vorher = man.get("status", "abnahme")
    felder = {"status": "abgenommen"}
    if text:
        felder.update(anmerkung=text, **({"anmerkung_arten": arten} if arten else {}))
    ok, w = kern.rufe("versionen.manifest_aendern", vd, **felder)
    if not ok:
        meld("Konnte nicht vorab liefern: " + str(w), False)
        return False
    ok, p = kern.rufe("lieferung.bereitstellen", k.projekt, k.bereich, k.modell, k.version, paket=False, vorab=True,
                      wuensche=bool(text))
    if not ok:
        kern.rufe("versionen.manifest_aendern", vd, status=vorher, vorab=False)
        meld(f"Vorab liefern hat nicht geklappt: {p}", False)
        return False
    paket_im_hintergrund(k.projekt, k.modell, k.version)
    if text:
        wuensche_in_chat(k, "ki", text, arten, wuensche)          # nach „📦 vorab geliefert“: die Wünsche zur Weiterarbeit
        a = auftrag_zum_modell(k)
        if a is None:                                             # ohne Auftrag: einen anlegen, damit die KI es sieht
            _vorab_auftrag_anlegen(k, text, arten)
    protokoll.log(f"Vorab geliefert {k.projekt}/{k.modell} v{k.version}" + (" mit Wünschen" if text else ""))
    runde_urteil(k, "vorab")
    k.aktualisieren()
    if text:
        meld(f"📦 Vorab geliefert ✓ – „{p.name}“ liegt fürs Spiel bereit (vorläufige Fassung). Deine Wünsche stehen im "
             "Chat; die KI arbeitet weiter am Modell.", True)
    else:
        meld(f"📦 Vorab geliefert ✓ – „{p.name}“ liegt fürs Spiel bereit (vorläufige Fassung). Das Modell bleibt in Arbeit; "
             "schick Wünsche, wenn es weitergehen soll.", True)
    return True


def _vorab_auftrag_anlegen(k, text: str, arten) -> str | None:
    mj = kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={}) or {}
    ok, neu = kern.rufe("auftraege.anlegen", k.projekt, {
        "titel": mj.get("name", k.modell), "bereich": k.bereich, "modell": k.modell, "weg": "ki",
        "absender": "timo", "beschreibung": text, "masse": [], "arten": arten})
    if not ok:
        return None
    kern.rufe("auftraege.status_setzen", k.projekt, neu["id"], "vorab", text, arten=arten, vorab_wuensche=True,
              vorab_version=int(k.version))
    return neu["id"]


def vorab_wuensche_schicken(k, meld, text: str, arten=None, wuensche: dict | None = None) -> bool:
    """Wünsche zu einem schon vorab gelieferten Modell (die gezeigte Version ist die Vorab-Lieferung): Sie gehen wie beim
    Nachbessern an die KI, die Lieferung bleibt, wie sie ist. Der Auftrag bleibt „vorab“, jetzt mit Wünschen."""
    from app.ui.aenderung_chips import normal
    vd = k.version_dir()
    if vd is None:
        return False
    text = (text or "").strip()
    if not text:
        meld("Schreib erst auf, was besser werden soll: eine Markierung am Modell oder eine Anmerkung.", False)
        return False
    if not geparkt_rueckfrage(k.projekt, k.bereich, k.modell):        # PK1: Modell ist geparkt – trotzdem senden?
        return False
    arten = normal(arten)
    wuensche_in_chat(k, "ki", text, arten, wuensche)
    kern.rufe("versionen.manifest_aendern", vd, anmerkung=text, **({"anmerkung_arten": arten} if arten else {}))
    a = auftrag_zum_modell(k)
    if a is not None and a.get("status") in ("vorab", "bereitgestellt", "abnahme"):
        kern.rufe("auftraege.status_setzen", k.projekt, a["id"], "vorab", text, arten=arten, vorab_wuensche=True,
                  vorab_version=int(k.version))
    elif a is not None:                     # läuft schon etwas (zurück, in Arbeit …): die Wünsche nur dazulegen
        kern.rufe("auftraege.hinweis_anhaengen", k.projekt, a["id"], "Neue Wünsche zur Vorab-Fassung: " + text)
    else:
        _vorab_auftrag_anlegen(k, text, arten)
    kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, {"status": "vorab"})
    protokoll.log(f"Wünsche zur Vorab-Fassung: {k.projekt}/{k.modell} v{k.version}")
    runde_urteil(k, "zurueck")
    k.aktualisieren()
    meld("Deine Wünsche stehen im Chat – die KI arbeitet an der nächsten Fassung. Das Spiel behält bis dahin die "
         "Vorab-Lieferung.", True)
    return True


def endgueltig_liefern(k, bestaetigen, meld, arbeitet=None) -> bool:
    """„✓ Doch fertig – endgültig liefern“ für die schon vorab gelieferte Version: dieselbe Version wird zur normalen
    Lieferung (ohne ``vorab``), Auftrag und Modell werden abgeschlossen."""
    vd = k.version_dir()
    if vd is None:
        return False
    if not bestaetigen("Endgültig liefern", f"v{k.version} ist schon vorab geliefert. Soll sie jetzt die endgültige "
                       "Fassung sein? Der Auftrag wird damit abgeschlossen.", "Ja, endgültig liefern", "Nein"):
        return False
    if arbeitet is not None:
        arbeitet()
    ok, p = kern.rufe("lieferung.bereitstellen", k.projekt, k.bereich, k.modell, k.version, paket=False)
    if not ok:
        meld(f"Endgültig liefern hat nicht geklappt: {p}", False)
        return False
    paket_im_hintergrund(k.projekt, k.modell, k.version)
    protokoll.log(f"Endgültig geliefert {k.projekt}/{k.modell} v{k.version}")
    runde_urteil(k, "abgenommen")
    k.aktualisieren()
    meld(f"✓ Endgültig geliefert – „{p.name}“ ist jetzt die fertige Fassung.", True)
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
    neu = (w or {}).get("zusammengefuehrt_in") if isinstance(w, dict) else None
    if neu:
        t = (kern.wert("auftraege.lade", k.projekt, neu, standard={}) or {}).get("titel", neu)
        meld(f"Die Abnahme ist zurückgenommen – v{k.version} wartet wieder auf dein Urteil. Wünsche dazu gehen in den "
             f"Auftrag „{t}“; der frühere Auftrag ist dort zusammengeführt.", True)
    else:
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
    runde_urteil(k, "verworfen")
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


# ---------------------------------------------------------------------------------------------- Wünsche in den Chat
WUNSCHBILDER = "wunschbilder"          # <version>/wunschbilder/m<nr>.png: Blick auf die Stelle beim Markieren (3D-Ansicht)
_gepostet = False                      # hat der laufende Nachbessern-Vorgang die Wünsche schon in den Chat geschrieben?


def wunschbild(vd: Path | None, m: dict | None = None) -> Path | None:
    """Bild zu einem Wunsch: Aufnahme beim Markieren, sonst das Vorschaubild der Version."""
    if vd is None:
        return None
    if m is not None:
        p = vd / WUNSCHBILDER / f"m{m.get('nr')}.png"
        if p.is_file():
            return p
    return kern.wert("chat.vorschaubild", vd, standard=None)


def wuensche_in_chat(k, weg: str, text: str = "", arten=None, wuensche: dict | None = None) -> int:
    """Beim Nachbessern: jeder Wunsch (Markierung bzw. freie Anmerkung) wird eine eigene Timo-Nachricht im Werkstatt-Chat –
    mit Kategorie, Bild der Stelle (bzw. Vorschau) und Pose. ``weg``: „ki“ (die KI soll antworten), „neu_kneten“, „farben“.

    ``wuensche`` = {"marken": [...], "frei": str, "frei_arten": [...], "alle_versionen": bool}; ohne Angabe gilt der Stand
    auf der Platte (offene Markierungen + Anmerkung der Version). Rückgabe: Zahl der Nachrichten."""
    global _gepostet
    _gepostet = True
    from app.ui.aenderung_chips import normal
    kern.rufe("runden.lebenszeichen", k.projekt, True)    # RU1: Nachbessern beginnt (bzw. verlängert) die Bewertungsrunde
    w = wuensche or {}
    a = auftrag_zum_modell(k)
    basis = {"bereich": k.bereich, "modell": k.modell, "auftrag": a["id"] if a else None}
    braucht = weg == "ki"
    md = k.modell_dir()
    if w.get("alle_versionen") and md is not None:
        quellen = []
        for n in kern.wert("projekte.versionen_liste", md, standard=[]):
            vd = md / "versionen" / f"v{n}"
            man = kern.wert("versionen.manifest_lesen", vd, standard={})
            if not traegt_wuensche(man):
                continue
            quellen.append((n, vd, offene_markierungen(vd), (man.get("anmerkung") or "").strip(), man.get("anmerkung_arten")))
    else:
        vd = k.version_dir()
        marken = [m for m in (w["marken"] if w.get("marken") is not None else offene_markierungen(vd)) if not m.get("erledigt")]
        frei = (w["frei"] if w.get("frei") is not None else anmerkung(vd)).strip()
        quellen = [(k.version, vd, marken, frei, w.get("frei_arten"))]
    n_msg = 0
    for n, vd, marken, frei, frei_arten in quellen:
        for m in marken:
            bild = wunschbild(vd, m)
            t = (m.get("text") or "").strip()
            if ist_allgemein(m):
                t = "(allgemein, fürs ganze Modell) " + t
            vorbilder = [vd / r for r in m.get("vorbilder") or [] if (vd / r).is_file()]     # BW1
            ok, _w = kern.rufe("chat.schreiben", k.projekt, "timo", t, name="Timo", bilder=[bild] if bild else [],
                               vorbilder=vorbilder, bezug={**basis, "version": n, "markierung": m.get("nr")}, art="wunsch",
                               arten=normal(m.get("arten")) or normal(arten), pose=m.get("pose"), braucht_antwort=braucht)
            n_msg += 1 if ok else 0
        if frei:
            bild = wunschbild(vd)
            ok, _w = kern.rufe("chat.schreiben", k.projekt, "timo", frei, name="Timo", bilder=[bild] if bild else [],
                               bezug={**basis, "version": n}, art="wunsch", arten=normal(frei_arten) or normal(arten),
                               braucht_antwort=braucht)
            n_msg += 1 if ok else 0
    if not n_msg and text.strip():
        vd = k.version_dir()
        bild = wunschbild(vd)
        ok, _w = kern.rufe("chat.schreiben", k.projekt, "timo", text.strip(), name="Timo", bilder=[bild] if bild else [],
                           bezug={**basis, "version": k.version}, art="wunsch", arten=normal(arten), braucht_antwort=braucht)
        n_msg += 1 if ok else 0
    if weg != "ki":
        was = "nur die Farben werden neu zugeordnet" if weg == "farben" else "wird neu geknetet"
        kern.rufe("chat.schreiben", k.projekt, "system", f"🔁 Nachbessern: {k.modell} v{k.version} – {was} (ohne KI-Sitzung).",
                  bezug={**basis, "version": k.version}, art="status", status="nachbessern")
    try:
        k.chat_gesendet.emit({**basis, "version": k.version})
    except (AttributeError, RuntimeError, TypeError):
        pass
    return n_msg


def ki_beauftragen(k, meld, text: str, arten=None, wuensche: dict | None = None) -> bool:
    """Schickt die Wünsche als Auftrag an die KI-Session (Status „zurück“ bzw. neuer Auftrag im Eingang).
    ``arten`` (z. B. ["oberflaeche"]) steht im Auftrag und in seinem Verlauf – die KI sieht so, was sie ändern soll.
    Jeder Wunsch steht außerdem als eigene Nachricht im Werkstatt-Chat (``wuensche_in_chat``)."""
    from app.ui.aenderung_chips import kurztext, normal
    vd = k.version_dir()
    if vd is None:
        return False
    if not text:
        meld("Schreib erst auf, was besser werden soll: eine Markierung am Modell oder eine Anmerkung.", False)
        return False
    if not geparkt_rueckfrage(k.projekt, k.bereich, k.modell):        # PK1: Modell ist geparkt – trotzdem senden?
        return False
    arten = normal(arten)
    wuensche_in_chat(k, "ki", text, arten, wuensche)        # vor dem Statuswechsel: der Chat fasst ihn dann kurz zusammen
    kern.rufe("versionen.manifest_aendern", vd, status="zurueck", anmerkung=text, **({"anmerkung_arten": arten} if arten else {}))
    kern.rufe("projekte.modell_speichern", k.projekt, k.bereich, k.modell, {"status": "zurueck"})
    a = auftrag_zum_modell(k)
    if a:
        ok_, _w = kern.rufe("auftraege.status_setzen", k.projekt, a["id"], "zurueck", text, arten=arten)
        if not ok_:                      # älterer Kern ohne „arten“: wenigstens den Text weitergeben
            kern.rufe("auftraege.status_setzen", k.projekt, a["id"], "zurueck", (f"[{kurztext(arten)}] " if arten else "") + text)
        aid = a["id"]
        # Andere Aufträge des Modells, die noch „wartet auf dich“ sagen, leben ab jetzt in diesem weiter
        kern.rufe("auftraege.abnahmen_zusammenfuehren", k.projekt, k.bereich or None, k.modell, aid,
                  f"Wünsche zu v{k.version} an die KI geschickt")
    else:
        mj = kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={})
        ok, neu = kern.rufe("auftraege.anlegen", k.projekt, {
            "titel": mj.get("name", k.modell), "bereich": k.bereich, "modell": k.modell, "weg": "ki",
            "absender": "timo", "beschreibung": text, "masse": [], "arten": arten})
        if not ok:
            meld(f"Ging nicht: {neu}", False)
            return False
        aid = neu["id"]
    protokoll.log(f"Nachbessern per KI: {k.projekt}/{aid}")
    runde_urteil(k, "zurueck")
    merke_weggeschickt(k)
    k.aktualisieren()
    st = kern.wert("ki_verbindung.status", standard={}) or {}
    if st.get("verbunden"):
        meld(f"Zurückgegeben – deine Wünsche stehen im Chat. {st.get('kurz', 'Die KI')} ist verbunden und holt sie ab.", True)
    else:
        meld(f"Zurückgegeben – deine Wünsche stehen im Chat. Gerade ist keine KI verbunden; sie warten dort "
             f"(oder sag einer KI-Sitzung: „Prüf den Auftrag {aid} im Projekt {k.projekt_name()}“).", True)
    return True


def materialplaetze(k, man: dict | None = None) -> list[str]:
    """Materialplätze für „nur Oberfläche“: aus dem Auftrag, sonst die benannten Materialien der Version."""
    a = auftrag_zum_modell(k)
    if a:
        p = kern.wert("materialien.plaetze_aus_auftrag", a, standard=None) or a.get("materialplaetze")
        if p:
            return [str(x) for x in p]
    man = man if man is not None else kern.wert("versionen.manifest_lesen", k.version_dir(), standard={})
    namen = [str(x) for x in (man.get("materialien") or []) if str(x) and not str(x).lower().startswith(("material", "mat_"))]
    return namen


def nur_farben_neu(k, meld, text: str, rumpf: dict | None = None) -> bool:
    """„Nur Oberfläche & Farbe“: nicht neu kneten – den Materialschritt auf der vorhandenen Version wiederholen.

    ``rumpf`` (bei Baugruppen, siehe ``baugruppe_der_version``): der Materialschritt läuft auf dem KI-Rumpf, danach
    wird die Baugruppe mit derselben teile.json neu gebaut – die Teile bleiben erhalten."""
    vd = k.version_dir()
    if vd is None:
        meld("Bitte zuerst ein Modell mit Version wählen.", False)
        return False
    ws = k.warteschlange
    if ws is None:
        meld("Die Warteschlange ist noch nicht verfügbar.", False)
        return False
    mz = (rumpf or {}).get("manifest", {}).get("materialzuordnung") or {}
    plaetze = [str(x) for x in (mz.get("plaetze") or [])] or materialplaetze(k)
    if not plaetze:
        meld("Für eine reine Farbänderung braucht das Modell Materialplätze (z. B. Holz, Metall). "
             "Leg sie in der 3D-Ansicht unter „Materialien“ fest – oder wähle zusätzlich „Form / 3D“, dann wird neu geknetet.", False)
        return False
    daten = {"projekt": k.projekt, "bereich": k.bereich, "modell": k.modell,
             "version": int(rumpf["version"]) if rumpf else int(k.version),
             "plaetze": plaetze, "geometrie_der_version": True, "arten": ["oberflaeche"],
             "basis_version": int(k.version), "nachbessern_arten": ["oberflaeche"]}
    if rumpf:
        daten["teile"] = rumpf["teile"]
        if mz.get("optionen"):
            daten["optionen"] = mz["optionen"]
    if text:
        daten["hinweis"] = "Nur Oberfläche & Farbe: " + text
    a = auftrag_zum_modell(k)
    if a:
        daten["auftrag"] = a["id"]
    try:
        ws.einreihen("materialien", daten)
    except Exception as e:  # noqa: BLE001
        meld(f"Konnte nicht einreihen: {e}", False)
        return False
    if a:
        kern.rufe("auftraege.status_setzen", k.projekt, a["id"], "in_arbeit", text or "Farben neu zuordnen", arten=["oberflaeche"])
    if text:
        kern.rufe("versionen.manifest_aendern", vd, anmerkung=text, anmerkung_arten=["oberflaeche"])
    protokoll.log(f"Nur Oberfläche neu: {k.projekt}/{k.modell} v{k.version} {plaetze}" + (f" (Rumpf v{rumpf['version']})" if rumpf else ""))
    k.aktualisieren()
    if rumpf:
        meld(f"Die Form bleibt – die Farben des KI-Rumpfs (v{rumpf['version']}) werden neu zugeordnet, danach wird die Baugruppe "
             "mit denselben Teilen neu gebaut. Die neue Version erscheint unter „Wartet auf dich“, sobald sie fertig ist.", True)
    else:
        meld("Die Form bleibt – nur die Farben werden neu zugeordnet. Die neue Version erscheint unter „Wartet auf dich“, sobald sie fertig ist.", True)
    return True


TEILE_HINWEIS = ("Teile ändern geht nicht durch neues Kneten: Die Teileliste der Baugruppe (teile.json) muss eine KI-Session "
                 "anpassen. Der Auftrag ist deshalb an die KI zurückgegeben.")


def baugruppe_der_version(md: Path | None, vd: Path | None, man: dict | None = None) -> dict | None:
    """Ist die Version eine Baugruppe (manifest quelle „baugruppe“ und teile.json vorhanden)?
    Dann {"teile": Spec aus teile.json, "version": Nr. des KI-Rumpfs, "manifest": Manifest des Rumpfs}, sonst None."""
    import json
    if md is None or vd is None:
        return None
    man = man if man is not None else kern.wert("versionen.manifest_lesen", vd, standard={})
    tj = vd / "teile.json"
    if man.get("quelle") != "baugruppe" or not tj.is_file():
        return None
    try:
        teile = json.loads(tj.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    n, rm = man.get("quell_version"), {}
    for _ in range(8):   # Rumpf einer Baugruppe aus einer Baugruppe: weiter zurück bis zur KI-Form
        if not n:
            break
        rm = kern.wert("versionen.manifest_lesen", md / "versionen" / f"v{int(n)}", standard={}) or {}
        if rm.get("quelle") != "baugruppe":
            break
        n = rm.get("quell_version")
    if not n:
        return None
    return {"teile": teile, "version": int(n), "manifest": rm}


def knet_werte(k, man: dict) -> dict:
    """Auflösung und Budget aus der Version, auf der nachgebessert wird (sonst Modell/Auftrag/Bereich).

    Auflösung: gewünschte Stufe der Version (ein Speicher-Rückfall auf 512 gilt nicht als Wunsch), sonst
    die Modell-Einstellung, sonst 1024. Budget: max_dreiecke der Version, sonst ``dreiecks_ziel``."""
    par = man.get("parameter") or {}
    einst = (kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={}) or {}).get("einstellungen") or {}
    aufl = par.get("aufloesung_gewuenscht") or par.get("aufloesung") or einst.get("aufloesung") or 1024
    tris = par.get("max_dreiecke") or dreiecks_ziel(k)
    return {"aufloesung": int(aufl), "max_dreiecke": int(tris) if tris else None}


def neu_kneten(k, meld, text: str, arten=None, wuensche: dict | None = None) -> bool:
    """Wie ``_neu_kneten`` (siehe dort); bei Erfolg wartet die Version nicht mehr auf Timo (merke_weggeschickt).
    Die Wünsche stehen danach im Werkstatt-Chat (ohne KI-Antwort nötig, außer der Weg führt doch zur KI)."""
    global _gepostet, _runde_erfasst
    from app.ui.aenderung_chips import nur_oberflaeche
    _gepostet = _runde_erfasst = False
    ok = _neu_kneten(k, meld, text, arten, wuensche)
    if ok and not _gepostet:
        wuensche_in_chat(k, "farben" if nur_oberflaeche(arten) else "neu_kneten", text, arten, wuensche)
    if ok and not _runde_erfasst:          # (Teile einer Baugruppe gehen über ki_beauftragen – dort schon erfasst)
        runde_urteil(k, "farben" if nur_oberflaeche(arten) else "neu_kneten")
    if ok:
        merke_weggeschickt(k)
        _alte_abnahmen_zusammenfuehren(k)
        k.aktualisieren()
    return ok


def _alte_abnahmen_zusammenfuehren(k):
    """Nach dem Nachbessern: andere Aufträge des Modells, die noch auf „abnahme“ stehen, im führenden zusammenführen."""
    a = auftrag_zum_modell(k)
    if a:
        kern.rufe("auftraege.abnahmen_zusammenfuehren", k.projekt, k.bereich or None, k.modell, a["id"],
                  f"Nachbessern von v{k.version}")


def _neu_kneten(k, meld, text: str, arten=None, wuensche: dict | None = None) -> bool:
    """„Nachbessern → neu kneten“, abhängig von der Version, auf der nachgebessert wird.

    Normale Version: neuer Knetlauf (Eingabebild der Version, neuer Seed, Auflösung/Budget der Version);
    nur „Oberfläche & Farbe“ → nur der Materialschritt.
    Baugruppe (teile.json): „Teile“ → Auftrag an die KI; nur „Oberfläche & Farbe“ → Materialschritt auf dem Rumpf;
    sonst wird nur der KI-Rumpf neu geknetet (Seed/Auflösung des Rumpfs) und die Baugruppe mit derselben teile.json
    automatisch neu gebaut. Jede neue Version bekommt basis_version und nachbessern_arten ins Manifest."""
    from app.ui.aenderung_chips import kurztext, normal, nur_oberflaeche
    vd = k.version_dir()
    if vd is None:
        meld("Bitte zuerst ein Modell mit Version wählen.", False)
        return False
    arten = normal(arten)
    man = kern.wert("versionen.manifest_lesen", vd, standard={})
    rumpf = baugruppe_der_version(k.modell_dir(), vd, man)
    if rumpf and "teile" in arten:
        def meld_ki(t, ok=True):
            meld((TEILE_HINWEIS + " " + t) if ok else t, ok)
        return ki_beauftragen(k, meld_ki, text or "Teile der Baugruppe ändern (teile.json anpassen).", arten, wuensche)
    if nur_oberflaeche(arten):
        return nur_farben_neu(k, meld, text, rumpf)
    text = ("Änderungswünsche" + (f" ({kurztext(arten)})" if arten else "") + ": " + text) if text else ""
    basis = {"basis_version": int(k.version), "nachbessern_arten": arten}
    if rumpf:
        rm = rumpf["manifest"]
        bild = quellbild(k.modell_dir(), rm) or quellbild(k.modell_dir(), man)
        if bild is None:
            meld("Kein Eingabebild gefunden – bitte in der Werkstatt eines hinzufügen.", False)
            return False
        werte = knet_werte(k, rm)
        seed = (rm.get("parameter") or {}).get("seed")
        seed = int(seed) if isinstance(seed, int) else neuer_seed(k.modell_dir())
        mz = rm.get("materialzuordnung") or man.get("materialzuordnung") or {}
        extra = {**basis, "teile": rumpf["teile"], "rumpf_version": rumpf["version"],
                 "materialplaetze": [str(x) for x in (mz.get("plaetze") or [])] or None,
                 "material_optionen": mz.get("optionen") or None}
        ok, m = kneten.einreihen(k, bild, werte["aufloesung"], werte["max_dreiecke"], 1, text, seed=seed, extra=extra)
        meld(m + (f" Nur der KI-Rumpf wird neu geknetet (wie v{rumpf['version']}: Seed {seed}, Stufe {werte['aufloesung']}); "
                  "danach baut das Programm die Baugruppe mit denselben Teilen neu. Die neue Version erscheint unter "
                  "„Wartet auf dich“, sobald sie fertig ist." if ok else ""), ok)
        return ok
    bild = quellbild(k.modell_dir(), man)
    if bild is None:
        meld("Kein Eingabebild gefunden – bitte in der Werkstatt eines hinzufügen.", False)
        return False
    werte = knet_werte(k, man)
    seed = neuer_seed(k.modell_dir())
    ok, m = kneten.einreihen(k, bild, werte["aufloesung"], werte["max_dreiecke"], 1, text, seed=seed, extra=basis)
    meld(m + (f" (neuer Zufallswert {seed}.) Die neue Version erscheint unter „Wartet auf dich“, sobald sie fertig ist." if ok else ""), ok)
    return ok


def neuer_seed(md: Path | None, standard: int = 42) -> int:
    """Höchster bisher benutzter Seed aller Versionen des Modells + 1 – sonst käme beim Nachbessern dieselbe Form heraus."""
    benutzt = []
    if md is not None:
        for n in kern.wert("projekte.versionen_liste", md, standard=[]):
            man = kern.wert("versionen.manifest_lesen", md / "versionen" / f"v{n}", standard={})
            sd = (man.get("parameter") or {}).get("seed")
            if isinstance(sd, int):
                benutzt.append(sd)
    return max(benutzt) + 1 if benutzt else standard


def dreiecks_ziel(k):
    """Dreiecksbudget: zuerst die Modell-Einstellung (Werkstatt, aktueller Wunsch), dann der Auftrag, zuletzt das Budget
    des Bereichs – dieselbe Reihenfolge wie beim Abholen und in der Warteschlange. (Früher kam der Auftrag zuerst:
    ein veralteter Auftragswert wie 1000 schlug dann Timos Einstellung 50 000.)"""
    e = (kern.wert("projekte.modell_lade", k.projekt, k.bereich, k.modell, standard={}) or {}).get("einstellungen") or {}
    if e.get("max_dreiecke"):
        return int(e["max_dreiecke"])
    a = auftrag_zum_modell(k)
    if a and a.get("max_dreiecke"):
        return int(a["max_dreiecke"])
    return k.budgets().get(k.bereich)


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


NEU_KNETEN_TEXT = ("Jetzt neu kneten mit meinen Wünschen", "Das Programm knetet sofort eine neue Version.")
NUR_FARBEN_TEXT = ("Farben neu zuordnen – Form bleibt", "Kein neues Kneten: nur die Materialien der Version werden neu gesetzt.")


def baue_nachbessern_menue(parent, neu_kneten_cb, ki_cb, arten=None):
    """Menü „Nachbessern“: oben „Was soll sich ändern?“ (Chips), darunter die zwei Wege.
    Gibt (Menü, Knopf neu kneten, Knopf KI) zurück; die Chips hängen als ``menue.chips`` am Menü."""
    from PySide6.QtWidgets import QMenu, QVBoxLayout, QWidget, QWidgetAction
    from app.ui.aenderung_chips import AenderungsChips, nur_oberflaeche
    from app.ui.bausteine import label
    from app.ui.panel_stil import AktionsKnopf
    menue = QMenu(parent)
    kopf = QWidget()
    v = QVBoxLayout(kopf)
    v.setContentsMargins(10, 8, 10, 6)
    v.setSpacing(6)
    v.addWidget(label("Was soll sich ändern?", "h3"))
    chips = AenderungsChips(arten)
    v.addWidget(chips)
    kopf.setFixedWidth(350)
    wa = QWidgetAction(menue)
    wa.setDefaultWidget(kopf)
    menue.addAction(wa)
    b_neu = AktionsKnopf("🖐️", *NEU_KNETEN_TEXT, neu_kneten_cb)
    b_ki = AktionsKnopf("🤖", "KI-Assistent beauftragen", "Deine KI-Session bekommt die Wünsche als Auftrag.", ki_cb)
    for b in (b_neu, b_ki):
        b.setFixedWidth(350)
        b.clicked.connect(menue.close)
        wa = QWidgetAction(menue)
        wa.setDefaultWidget(b)
        menue.addAction(wa)

    def anpassen(a):
        titel, text = NUR_FARBEN_TEXT if nur_oberflaeche(a) else NEU_KNETEN_TEXT
        b_neu.setze_text(titel, text)
        b_neu.symbol.setText("🎨" if nur_oberflaeche(a) else "🖐️")
    chips.geaendert.connect(anpassen)
    anpassen(chips.arten())
    menue.chips = chips
    return menue, b_neu, b_ki
