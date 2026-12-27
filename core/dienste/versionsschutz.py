"""Versionsschutz (VS1): eine abgelegte Version wird nicht stillschweigend geleert oder überschrieben.

„Abgelegt“ heißt: ``manifest.json`` liegt im Versionsordner. Das Manifest wird bei jedem Ablageweg zuletzt geschrieben
(Kneten, Materialien, Schaden, Baugruppe, Nachbearbeiten, Bestand, Skripte über ``versionen.manifest_schreiben``).

Drei Stufen:

1. **API:** ``versionen.manifest_schreiben`` verweigert ein zweites, neues Manifest (``VersionGeschuetzt``); das
   Fortschreiben desselben Manifests (gleiches ``erstellt``/``version``) bleibt erlaubt. Ausnahme nur mit
   ``ueberschreiben=True`` – dann liegt vorher eine vollständige Kopie der Version im Papierkorb (Art „sicherung“).
   Wer eine eigene, noch nicht abgenommene Version bewusst neu befüllen will, ruft ``ersetzen_vorbereiten`` (Sicherung,
   Schutz aufheben, Manifest weg) und legt danach wie gewohnt ab.
2. **Dateisystem:** Nach dem Ablegen sind die Datendateien schreibgeschützt (``chmod a-w``): alle GLBs im Versionsordner,
   ``teile.json``, ``materialzuordnung.json`` und alles unter ``vorschau/``, ``beilagen/``, ``teile/``, ``texturen/``.
   Beschreibbar bleiben, was die App später legitim ändert: ``manifest.json`` (Status, Abnahme, Anmerkung),
   ``markierungen.json`` (Wünsche), ``wunschbilder/`` (auch Vorbild-Bilder ``vorbild_*``, BW1), ``markierungen/``, ``bericht.md``,
   ``aenderungen.json`` + ``aenderungen/`` (Änderungsbericht, AE1 – geschrieben per ``nachtrag``) und alles Unbekannte.
   ``_datei.schreiben``/``kopieren`` respektieren den Schutz (sie ersetzen sonst per ``os.replace`` auch
   schreibgeschützte Dateien).
3. **Prüfung:** ``pruefen`` meldet leere Versionen mit Manifest, fehlende oder geänderte Dateien (Prüfsummen aus
   ``manifest.dateien``) und Versionen, deren Inhalt bis auf die Wünsche verschwunden ist (Prüfliste „Version vollständig“).

Nachträge (Beilage ergänzen, Grundriss speichern, Draufsicht, Änderungsbericht AE1) laufen über ``nachtrag``: Schutz kurz aufheben, schreiben,
wieder schützen, Prüfsumme im Manifest nachziehen und den Nachtrag vermerken. Abgenommene Versionen sind eingefroren
(siehe ``lieferung``): dort verweigert ``nachtrag`` – Änderungen gehören in eine neue Version.

Grenze: ``chmod a-w`` auf Dateien verhindert Überschreiben, nicht Löschen (``unlink`` braucht nur Schreibrecht am
Ordner, und den braucht die App für Manifest und Wünsche). Gelöschte Dateien zeigt die Prüfung an.
"""
from __future__ import annotations

import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path

from core.dienste import _datei as d

MANIFEST = "manifest.json"
EINGEFROREN = ("abgenommen",)                    # Status, in dem auch Nachträge verweigert werden
DATEN_DATEIEN = ("teile.json", "materialzuordnung.json")
DATEN_ORDNER = ("vorschau", "beilagen", "teile", "texturen", "erzeuger")   # erzeuger/: Bauplan (WB1, bauplan.py)
_SCHREIB = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH


class VersionGeschuetzt(PermissionError):
    """Eine abgelegte Version (mit Manifest) darf so nicht überschrieben oder geleert werden."""


# ------------------------------------------------------------------------------------------------- Grundlagen
def ist_abgelegt(version_dir) -> bool:
    return (Path(version_dir) / MANIFEST).is_file()


def version_von(pfad) -> Path | None:
    """Versionsordner (…/versionen/v<n>), in dem ``pfad`` liegt (oder der er ist); sonst None."""
    p = Path(pfad)
    for kandidat in (p, *p.parents):
        if kandidat.parent.name == "versionen" and re.fullmatch(r"v\d+", kandidat.name):
            return kandidat
    return None


def ist_datendatei(version_dir, pfad) -> bool:
    """Gehört ``pfad`` zu den Datendateien, die nach dem Ablegen schreibgeschützt werden?"""
    try:
        rel = Path(pfad).relative_to(Path(version_dir))
    except ValueError:
        return False
    teile = rel.parts
    if not teile or any(t.startswith(".") for t in teile):   # .tmp_… beim atomaren Schreiben
        return False
    if len(teile) == 1:
        return teile[0].lower().endswith(".glb") or teile[0] in DATEN_DATEIEN
    return teile[0] in DATEN_ORDNER


def datendateien(version_dir) -> list[Path]:
    vd = Path(version_dir)
    if not vd.is_dir():
        return []
    return sorted(p for p in vd.rglob("*") if p.is_file() and not p.is_symlink() and ist_datendatei(vd, p))


def ist_schreibgeschuetzt(pfad) -> bool:
    return not (Path(pfad).stat().st_mode & _SCHREIB)


def _sperren(p: Path) -> None:
    m = p.stat().st_mode
    if m & _SCHREIB:
        os.chmod(p, stat.S_IMODE(m) & ~_SCHREIB)


def _entsperren(p: Path) -> None:
    m = p.stat().st_mode
    if not m & stat.S_IWUSR:
        os.chmod(p, stat.S_IMODE(m) | stat.S_IWUSR)


def schuetzen(version_dir) -> int:
    """Datendateien der Version schreibgeschützt machen (``chmod a-w``). Gibt die Zahl der Dateien zurück."""
    n = 0
    for p in datendateien(version_dir):
        try:
            _sperren(p)
            n += 1
        except OSError:
            pass
    return n


def freigeben(version_dir, dateien=None) -> int:
    """Schreibschutz aufheben (nur für den Besitzer) – alle Datendateien oder nur ``dateien``."""
    ziele = datendateien(version_dir) if dateien is None else [Path(p) for p in dateien]
    n = 0
    for p in ziele:
        if p.is_file():
            _entsperren(p)
            n += 1
    return n


def _status(version_dir) -> str:
    try:
        return str(d.json_lesen(Path(version_dir) / MANIFEST).get("status") or "")
    except (FileNotFoundError, ValueError, AttributeError):
        return ""


def _name(version_dir) -> str:
    vd = Path(version_dir)
    return f"{vd.parent.parent.name} {vd.name}"


def ist_fortschreibung(version_dir, daten: dict) -> bool:
    """Ist ``daten`` dasselbe Manifest, nur ergänzt (gelesen, geändert, zurückgeschrieben)? Kennzeichen: gleiches
    ``erstellt`` (muss gesetzt sein) und gleiche ``version``. Ein neu gebautes Manifest trägt einen neuen Zeitstempel."""
    try:
        alt = d.json_lesen(Path(version_dir) / MANIFEST)
    except (FileNotFoundError, ValueError):
        return False
    if not isinstance(alt, dict) or not isinstance(daten, dict) or not alt.get("erstellt"):
        return False
    return daten.get("erstellt") == alt.get("erstellt") and daten.get("version") == alt.get("version")


# ------------------------------------------------------------------------------------------------- Sicherung, Ersetzen
def sichern(version_dir, grund: str = "") -> dict:
    """Vollständige Kopie der Version in den Papierkorb (Art „sicherung“). Gibt den Papierkorb-Eintrag zurück."""
    from core.dienste import papierkorb
    return papierkorb.sicherung_anlegen(Path(version_dir), grund)


def ersetzen_vorbereiten(version_dir, grund: str) -> dict | None:
    """Eine eigene, noch nicht abgenommene Version bewusst neu befüllen: Sicherung im Papierkorb, Schutz aufheben,
    ``manifest.json`` entfernen. Danach wie bei einer neuen Version ablegen (``manifest_schreiben`` schützt wieder).
    Gibt den Papierkorb-Eintrag zurück (None, wenn die Version noch gar nicht abgelegt war)."""
    vd = Path(version_dir)
    if not str(grund or "").strip():
        raise ValueError("Bitte einen Grund angeben – er steht in der Sicherung im Papierkorb.")
    if not ist_abgelegt(vd):
        return None
    if _status(vd) in EINGEFROREN:
        raise VersionGeschuetzt(f"{_name(vd)} ist abgenommen und damit eingefroren. Lege eine neue Version an.")
    meta = sichern(vd, grund)
    freigeben(vd)
    (vd / MANIFEST).unlink()
    return meta


def nur_unfertige_entfernen(version_dir) -> bool:
    """Halb angelegte Version nach einem Fehler entfernen – nur, wenn sie noch kein Manifest hat."""
    import shutil
    vd = Path(version_dir)
    if ist_abgelegt(vd):
        return False
    shutil.rmtree(vd, ignore_errors=True)
    return True


# ------------------------------------------------------------------------------------------------- Nachtrag
@contextmanager
def nachtrag(*ziele, wer: str = ""):
    """Datei(en) einer abgelegten Version nachträglich schreiben (Beilage ergänzen, Grundriss, Draufsicht).

    Vor dem Schreiben: abgenommene Version → ``VersionGeschuetzt``; vorhandene Zieldateien kurz beschreibbar.
    Danach: wieder schützen, Prüfsumme in ``manifest.dateien`` nachziehen (falls dort geführt) und den Nachtrag unter
    ``manifest.nachtraege`` vermerken. Ohne Manifest (Version entsteht gerade) läuft alles unverändert durch."""
    pfade = [Path(z) for z in ziele]
    vd = version_von(pfade[0]) if pfade else None
    if vd is None or not ist_abgelegt(vd):
        yield vd
        return
    if _status(vd) in EINGEFROREN:
        raise VersionGeschuetzt(f"{_name(vd)} ist abgenommen und damit eingefroren – "
                                f"{', '.join(p.name for p in pfade)} nicht geschrieben. Lege eine neue Version an.")
    for p in pfade:
        if p.is_file():
            _entsperren(p)
    ok = False
    try:
        yield vd
        ok = True
    finally:
        for p in pfade:
            if p.is_file() and ist_datendatei(vd, p):
                try:
                    _sperren(p)
                except OSError:
                    pass
    if ok:
        _vermerken(vd, pfade, wer)


def _vermerken(vd: Path, pfade: list[Path], wer: str) -> None:
    man = d.json_lesen(vd / MANIFEST, {})
    dateien = man.get("dateien") if isinstance(man.get("dateien"), dict) else None
    liste = list(man.get("nachtraege") or [])
    for p in pfade:
        if not p.is_file():
            continue
        rel = p.relative_to(vd).as_posix()
        if dateien is not None and rel in dateien:
            dateien[rel] = d.sha256_datei(p)
        liste.append({"datei": rel, "zeit": d.jetzt(), **({"von": wer} if wer else {})})
    man["nachtraege"] = liste[-50:]
    d.json_schreiben(vd / MANIFEST, man)


# ------------------------------------------------------------------------------------------------- Prüfung
_SHA_CACHE: dict[tuple, str] = {}
SHA_CACHE_MAX = 8192            # AB1: großzügig (ein Projekt hat schnell > 800 Datendateien); nur ~150 Byte je Eintrag


def _sha(p: Path) -> str:
    """sha256 einer Datei, zwischengespeichert je (Pfad, Änderungszeit, Größe). Ist der Speicher voll, fliegt
    der älteste Eintrag – nie alles auf einmal (sonst rechnet jede Prüfliste alle Prüfsummen neu)."""
    st = p.stat()
    k = (str(p), st.st_mtime_ns, st.st_size)
    if k not in _SHA_CACHE:
        while len(_SHA_CACHE) >= SHA_CACHE_MAX:
            _SHA_CACHE.pop(next(iter(_SHA_CACHE)))
        _SHA_CACHE[k] = d.sha256_datei(p)
    return _SHA_CACHE[k]


def pruefen(version_dir) -> list[str]:
    """Probleme einer Version als Sätze (leer = alles da). Prüft nur, ändert nichts."""
    vd = Path(version_dir)
    if not vd.is_dir():
        return []
    probleme: list[str] = []
    abgelegt = ist_abgelegt(vd)
    glbs = [p for p in vd.glob("*.glb") if p.is_file()]
    if not abgelegt:
        if (vd / "markierungen.json").is_file() and not glbs:
            probleme.append("Version ohne Manifest und ohne Modell, aber mit Wünschen – der Inhalt wurde "
                            "vermutlich geleert (Sicherung oder Papierkorb prüfen)")
        return probleme
    if not datendateien(vd):
        probleme.append("Version leer, aber Manifest vorhanden – keine Modell-, Vorschau- oder Beilagendatei mehr da")
    try:
        man = d.json_lesen(vd / MANIFEST)
    except ValueError:
        return probleme + ["manifest.json ist kein gültiges JSON"]
    fehlt, geaendert = [], []
    for rel, sha in ((man.get("dateien") or {}) if isinstance(man, dict) else {}).items():
        p = vd / rel
        if not p.is_file():
            fehlt.append(rel)
        elif isinstance(sha, str) and len(sha) == 64:
            try:
                if _sha(p) != sha:
                    geaendert.append(rel)
            except OSError:
                pass
    if fehlt:
        probleme.append("fehlt: " + ", ".join(fehlt))
    if geaendert:
        probleme.append("Inhalt geändert (Prüfsumme passt nicht zum Manifest): " + ", ".join(geaendert))
    return probleme


def pruefpunkt(version_dir) -> dict | None:
    """Prüflisten-Eintrag „Version vollständig“ – nur, wenn etwas nicht stimmt."""
    probleme = pruefen(version_dir)
    if not probleme:
        return None
    return {"punkt": "Version vollständig", "ok": False, "text": "; ".join(probleme)}
