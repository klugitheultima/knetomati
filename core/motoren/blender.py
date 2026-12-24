"""Blender headless: Skripte aus werkzeuge/blender/ ausführen (Auftrag: …ERGEBNIS {json} als letzte Zeile)."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
from pathlib import Path

PROG = Path(__file__).resolve().parents[2]
SKRIPTE = PROG / "werkzeuge" / "blender"


class BlenderFehler(RuntimeError):
    pass


def blender_bin() -> str:
    try:
        from core import pfade
        b = pfade.blender_bin()
        if b:
            return b
    except Exception:
        pass
    return os.environ.get("KNETOMATI_BLENDER") or shutil.which("blender") or ""


def ausfuehren(skript: str, *args, timeout=600) -> dict:
    """blender -b --python werkzeuge/blender/<skript> -- args; liefert das JSON der Zeile „ERGEBNIS {…}“."""
    exe = blender_bin()
    if not exe:
        raise BlenderFehler("Blender nicht gefunden (Env KNETOMATI_BLENDER oder PATH).")
    pfad = SKRIPTE / skript
    if not pfad.is_file():
        raise BlenderFehler(f"Blender-Skript fehlt: {pfad}")
    cmd = [exe, "-b", "--factory-startup", "-noaudio", "--python", str(pfad), "--", *[str(a) for a in args]]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         start_new_session=True)
    try:
        ausgabe, _ = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.communicate()
        raise BlenderFehler(f"Blender-Zeitüberschreitung nach {timeout} s ({skript})")
    ergebnis = None
    for zeile in ausgabe.splitlines():
        if zeile.startswith("ERGEBNIS "):
            try:
                ergebnis = json.loads(zeile[len("ERGEBNIS "):])
            except json.JSONDecodeError:
                pass
    if ergebnis is None:
        ende = "\n".join(ausgabe.strip().splitlines()[-15:])
        raise BlenderFehler(f"Blender ({skript}) lieferte kein Ergebnis (Code {p.returncode}):\n{ende}")
    if isinstance(ergebnis, dict) and ergebnis.get("fehler"):
        raise BlenderFehler(f"{skript}: {ergebnis['fehler']}")
    return ergebnis


def vorschau(glb, ziel_prefix, winkel=(30, 150), oben="+Y", zustand=True) -> list[Path]:
    """Vorschaubilder <ziel_prefix>_<i>.png. Hat die GLB Clips mit einer markanten Stellung (z. B. ausgefahren), kommt
    ``zustand_<name>_0.png`` daneben dazu (zustand=False schaltet das ab; ein Fehler dabei kostet nur dieses Bild)."""
    Path(ziel_prefix).parent.mkdir(parents=True, exist_ok=True)
    erg = ausfuehren("vorschau.py", glb, ziel_prefix, ",".join(str(w) for w in winkel), 768, oben)
    dateien = [Path(p) for p in erg["dateien"]]
    if zustand:
        try:
            dateien += zustand_vorschau(glb, Path(ziel_prefix).parent, winkel[0] if winkel else 30, oben)
        except Exception:  # noqa: BLE001 – Zusatzbild, kein Muss
            pass
    return dateien


def zustand_vorschau(glb, ordner, winkel=30, oben="+Y") -> list[Path]:
    """Ein Bild der Hauptstellung (siehe core.dienste.zustaende.hauptzustand, nur aus Clips) als ``zustand_<name>_0.png``."""
    import tempfile
    from core.dienste import zustaende
    if not zustaende.hat_zustaende(glb):
        return []
    h = zustaende.hauptzustand(zustaende.ermitteln(glb), nur_clips=True)
    if h is None:
        return []
    with tempfile.TemporaryDirectory(prefix="zustand_") as tmp:
        posiert = zustaende.posiertes_glb(glb, h, Path(tmp) / "posiert.glb")
        erg = ausfuehren("vorschau.py", posiert, Path(ordner) / f"zustand_{zustaende.slug(h['name'])}", str(winkel), 768, oben)
    return [Path(p) for p in erg["dateien"]]


def reduzieren(glb_ein, glb_aus, ziel_dreiecke, oben="+Y", grenzschutz=True, gewichte: list[dict] | None = None) -> dict:
    """Decimate auf ziel_dreiecke; grenzschutz hält Material- und Farbgrenzen fest (siehe reduzieren.py).
    gewichte: [{"min": [x,y,z], "max": [x,y,z], "gewicht": 0…1}] (Dateiachsen) – kleines Gewicht = weniger reduziert."""
    Path(glb_aus).parent.mkdir(parents=True, exist_ok=True)
    args = [glb_ein, glb_aus, int(ziel_dreiecke), oben, "an" if grenzschutz else "aus"]
    if gewichte:
        args.append(json.dumps(gewichte))
    return ausfuehren("reduzieren.py", *args, timeout=1800)


def anpassen(glb_ein, glb_aus, masse: list[dict], oben="+Y", einheit="m") -> dict:
    Path(glb_aus).parent.mkdir(parents=True, exist_ok=True)
    return ausfuehren("anpassen.py", glb_ein, glb_aus, json.dumps(masse or []), oben, einheit, timeout=1800)


def messen(glb, oben="+Y") -> dict:
    return ausfuehren("messen.py", glb, oben)


def zusammenbauen(teile: list[dict], glb_aus, oben="+Y", wurzel="Modell", ziel="godot", optionen: dict | None = None,
                  clips: list[dict] | None = None) -> dict:
    """Teil-GLBs zu einer GLB mit benannten Knoten, Hierarchie, Gelenk-Knoten und extras (siehe zusammenbauen.py).
    teile: [{name, glb, art, position, drehung, eltern, beweglich, material, kollision, baustein}]; Teile der Art
    „anker“ brauchen keine glb (leerer Knoten). ziel: godot (Kollisions-Suffixe) | threejs (Kollision als Daten).
    optionen: {wurzel: false, gelenke: "im_teil", kollision: false, szene_extras}; clips: Drehspuren -> glTF-Animationen."""
    import tempfile
    Path(glb_aus).parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="zusammenbauen_") as tmp:
        datei = Path(tmp) / "teile.json"
        liste = [{**t, "glb": str(t["glb"]) if t.get("glb") else None} for t in teile]
        inhalt = {"teile": liste, "optionen": optionen or {}, "clips": clips or []} if (optionen or clips) else liste
        datei.write_text(json.dumps(inhalt, ensure_ascii=False), encoding="utf-8")
        return ausfuehren("zusammenbauen.py", datei, glb_aus, oben, wurzel, ziel, timeout=1800)


def teile_trennen(glb_ein, regeln: list[dict], ziel_ordner, oben="+Y", optionen: dict | None = None) -> dict:
    """Teile aus einer GLB entfernen oder abtrennen (siehe werkzeuge/blender/teile_trennen.py).
    Schreibt ziel_ordner/rest.glb und ziel_ordner/<name>.glb je abgetrenntem Teil.
    Rückgabe: {rest, teile, regeln, warnungen, dreiecke_vorher, bbox_vorher}."""
    import tempfile
    Path(ziel_ordner).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="teile_trennen_") as tmp:
        datei = Path(tmp) / "regeln.json"
        datei.write_text(json.dumps({"regeln": regeln, "optionen": optionen or {}}, ensure_ascii=False), encoding="utf-8")
        return ausfuehren("teile_trennen.py", glb_ein, ziel_ordner, datei, oben, timeout=1800)


def baustein(art: str, parameter: dict | None, glb_aus, oben="+Y") -> dict:
    """Prozedurales Bauteil (werkzeuge/blender/bausteine.py): wendeltreppe, treppe_gerade, leiter, gelaender, podest,
    rohr, ringoese, Fahrzeug: rad, leuchte, fuge, sticker_flaeche, kette (+ Strecken-Bausteine). Maße in Metern, Punkte/Anker in Dateiachsen.
    Rückgabe u. a. {dreiecke, dreiecke_kollision, masse_m, objekte, anker, anker_richtung, ursprung, info, hinweise}."""
    import tempfile
    Path(glb_aus).parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="baustein_") as tmp:
        datei = Path(tmp) / "parameter.json"
        datei.write_text(json.dumps(parameter or {}, ensure_ascii=False), encoding="utf-8")
        return ausfuehren("bausteine.py", art, datei, glb_aus, oben, timeout=300)
