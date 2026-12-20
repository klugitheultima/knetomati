"""Materialkatalog (lernend, in Ebenen) und Anwenden von Materialplätzen auf eine Modellversion.

Ebenen, von unten nach oben (spätere überschreiben Feld für Feld, Aliase und gelernte Farben werden vereinigt):
  programm   programm/daten/materialien_standard.toml
  werkstatt  <werkstatt>/daten/wissen/materialien.toml (+ materialien_gelernt.toml)
  projekt    projekte/<id>/wissen/materialien.toml     (+ materialien_gelernt.toml)
Die Datei *_gelernt.toml schreibt nur dieses Modul; die Handdatei bleibt unangetastet (Kommentare bleiben).
Siehe planung/technik/materialsystem.md.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import tomllib
from pathlib import Path

from core import pfade
from core.dienste import _datei as d
from core.dienste import glb as glb_info
from core.dienste import projekte, versionen
from core.motoren import blender

PROG = Path(__file__).resolve().parents[2]
STANDARD_DATEI = PROG / "daten" / "materialien_standard.toml"
EBENEN = ("programm", "werkstatt", "projekt")
ROLLEN = ("fest", "umfaerbbar_team", "umfaerbbar_fraktion", "leuchtend")
_UMFAERBBAR = {"umfaerbbar_team": "team", "umfaerbbar_fraktion": "fraktion"}
GEO_FELDER = ("bevorzugt_duenn", "flaechig", "hoehe", "normale", "geo_gewicht", "ort")   # optionale Geometrie-Hinweise
_GRUPPEN_FELDER = ("toleranz", "rauheit", "metall", "rolle", "emission", "emission_staerke") + GEO_FELDER
LERN_ABSTAND = 6.0   # Lab-Abstand, unter dem eine gelernte Farbe mit einer vorhandenen verschmilzt


def norm(name: str) -> str:
    """Vergleichsform eines Namens: klein, ohne Leerzeichen/_/-."""
    return re.sub(r"[\s_\-]+", "", str(name)).casefold()


# ----------------------------------------------------------------------------
# Pfade
# ----------------------------------------------------------------------------
def ordner(ebene: str, projekt: str | None = None) -> Path | None:
    if ebene == "programm":
        return STANDARD_DATEI.parent
    if ebene == "werkstatt":
        return pfade.daten() / "wissen"
    if ebene == "projekt":
        if not projekt:
            raise ValueError("Ebene „projekt“ braucht eine Projekt-ID.")
        return projekte.projekt_pfad(projekt) / "wissen"
    raise ValueError(f"Unbekannte Ebene: {ebene}")


def dateien(ebene: str, projekt: str | None = None) -> list[Path]:
    """Dateien einer Ebene in Lesereihenfolge (Hand, dann gelernt)."""
    if ebene == "programm":
        return [STANDARD_DATEI]
    o = ordner(ebene, projekt)
    return [o / "materialien.toml", o / "materialien_gelernt.toml"]


def gelernt_datei(ebene: str, projekt: str | None = None) -> Path:
    if ebene == "programm":
        raise ValueError("Die Programm-Ebene wird nicht beschrieben.")
    return ordner(ebene, projekt) / "materialien_gelernt.toml"


def _lesen(pfad: Path) -> dict:
    try:
        with open(pfad, "rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        return {}


# ----------------------------------------------------------------------------
# Laden und Zusammenführen
# ----------------------------------------------------------------------------
def _vereinen(ziel: dict, quelle: dict, ebene: str) -> None:
    for gname, g in (quelle.get("gruppe") or {}).items():
        ziel["gruppen"].setdefault(gname, {}).update(g)
    for mname, m in (quelle.get("material") or {}).items():
        alt = ziel["materialien"].get(mname)
        if alt is None:
            ziel["materialien"][mname] = {**m, "name": mname, "ebene": ebene,
                                          "aliase": list(m.get("aliase") or []), "gelernt": list(m.get("gelernt") or [])}
            continue
        for k, v in m.items():
            if k in ("aliase", "gelernt"):
                alt[k] = list(alt.get(k) or []) + [x for x in v if x not in (alt.get(k) or [])]
            else:
                alt[k] = v
        alt["ebene"] = ebene


def laden(projekt: str | None = None) -> dict:
    """Zusammengeführter Katalog {"gruppen": {…}, "materialien": {Name: Eintrag}}."""
    kat = {"gruppen": {}, "materialien": {}}
    for ebene in EBENEN:
        if ebene == "projekt" and not projekt:
            continue
        for pfad in dateien(ebene, projekt):
            _vereinen(kat, _lesen(pfad), ebene)
    return kat


def zusammenfuehren(*kataloge_roh: dict) -> dict:
    """Mehrere rohe TOML-Dicts (unten → oben) zusammenführen (für Tests und Vorschau)."""
    kat = {"gruppen": {}, "materialien": {}}
    for i, roh in enumerate(kataloge_roh):
        _vereinen(kat, roh, EBENEN[min(i, 2)])
    return kat


def finde(katalog: dict, name: str) -> dict | None:
    """Eintrag zu Name oder Alias (norm-gleich)."""
    n = norm(name)
    for m in katalog["materialien"].values():
        if norm(m["name"]) == n:
            return m
    for m in katalog["materialien"].values():
        if n in {norm(a) for a in m.get("aliase", [])}:
            return m
    return None


def _gruppenkette(katalog: dict, gruppe: str) -> list[dict]:
    kette, gesehen = [], set()
    while gruppe and gruppe not in gesehen and gruppe in katalog["gruppen"]:
        gesehen.add(gruppe)
        g = katalog["gruppen"][gruppe]
        kette.append(g)
        gruppe = g.get("uebergruppe")
    return kette


def wert(katalog: dict, eintrag: dict, feld: str, standard=None):
    """Feldwert mit Vererbung: Eintrag → Gruppe → Übergruppen."""
    if eintrag.get(feld) is not None:
        return eintrag[feld]
    for g in _gruppenkette(katalog, eintrag.get("gruppe", "")):
        if g.get(feld) is not None:
            return g[feld]
    return standard


def platz_aufloesen(katalog: dict, name: str) -> dict:
    """Platz für das Blender-Skript. Unbekannte Namen liefern {"name", "unbekannt": True}."""
    e = finde(katalog, name)
    if e is None:
        return {"name": name, "gruppe": "", "rolle": "fest", "farbe": "#808080", "erkennung": [], "unbekannt": True}
    rolle = wert(katalog, e, "rolle", "fest")
    tol = wert(katalog, e, "toleranz", 22)
    erk = [{"farbe": x["farbe"], "toleranz": x.get("toleranz") or tol} for x in (e.get("erkennung") or []) if x.get("farbe")]
    erk += [{"farbe": x["farbe"], "toleranz": x.get("toleranz") or LERN_ABSTAND * 2} for x in (e.get("gelernt") or []) if x.get("farbe")]
    if not erk and e.get("farbe") and rolle not in _UMFAERBBAR:
        erk = [{"farbe": e["farbe"], "toleranz": tol}]
    platz = {"name": name, "katalog": e["name"], "gruppe": e.get("gruppe", ""), "rolle": rolle,
             "farbe": e.get("farbe") or "#808080", "erkennung": erk,
             "rauheit": wert(katalog, e, "rauheit", 0.8), "metall": wert(katalog, e, "metall", 0.0)}
    if rolle == "leuchtend" or e.get("emission"):
        platz["emission"] = wert(katalog, e, "emission", e.get("farbe"))
        platz["emission_staerke"] = wert(katalog, e, "emission_staerke", 2.0)
    if rolle in _UMFAERBBAR:
        platz["umfaerbbar"] = _UMFAERBBAR[rolle]
    for f in GEO_FELDER:   # optional, auch von der Gruppe geerbt
        v = wert(katalog, e, f)
        if v is not None:
            platz[f] = list(v) if isinstance(v, (list, tuple)) else v
    return platz


# ----------------------------------------------------------------------------
# Schreiben: Einträge ergänzen und lernen (immer in *_gelernt.toml der Ebene)
# ----------------------------------------------------------------------------
def _wert_toml(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {_wert_toml(x)}" for k, x in v.items() if x is not None) + " }"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_wert_toml(x) for x in v) + "]"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{s}"'


def _schluessel(k: str) -> str:
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else _wert_toml(k)


def _toml_katalog(roh: dict) -> str:
    z = ["# Von Knet-O-MatI geschrieben (Lernen aus Aufträgen und Korrekturen). Gern von Hand ändern,",
         "# aber Kommentare gehen beim nächsten Lernen verloren. Eigene Notizen in materialien.toml schreiben.", ""]
    for abschnitt in ("gruppe", "material"):
        for name, feld in (roh.get(abschnitt) or {}).items():
            z.append(f"[{abschnitt}.{_schluessel(name)}]")
            for k, v in feld.items():
                if v is not None and k not in ("name", "ebene"):
                    z.append(f"{_schluessel(k)} = {_wert_toml(v)}")
            z.append("")
    return "\n".join(z)


def _aendern(ebene: str, projekt: str | None, f) -> dict:
    pfad = gelernt_datei(ebene, projekt)
    roh = _lesen(pfad)
    f(roh)
    d.schreiben(pfad, _toml_katalog(roh))
    return roh


def eintrag_setzen(ebene: str, projekt: str | None, name: str, **felder) -> None:
    """Material (neu) anlegen oder Felder setzen (z. B. gruppe=, farbe=, rolle=). Schreibt in *_gelernt.toml."""
    def f(roh):
        m = roh.setdefault("material", {}).setdefault(name, {})
        for k, v in felder.items():
            if v is not None:
                m[k] = v
    _aendern(ebene, projekt, f)


def alias_ergaenzen(ebene: str, projekt: str | None, name: str, alias: str, katalog: dict | None = None) -> None:
    """Alias zum Material `name` ergänzen (legt bei Bedarf einen leeren Eintrag der Ebene an)."""
    katalog = katalog or laden(projekt)
    e = finde(katalog, name)
    ziel = e["name"] if e else name
    def f(roh):
        m = roh.setdefault("material", {}).setdefault(ziel, {})
        al = list(m.get("aliase") or [])
        if norm(alias) != norm(ziel) and norm(alias) not in {norm(a) for a in al}:
            al.append(alias)
        m["aliase"] = al
    _aendern(ebene, projekt, f)


def lernen(projekt: str | None, name: str, farbe: str, herkunft: str = "", ebene: str = "projekt",
           toleranz: float | None = None) -> dict:
    """Korrektur lernen: Die Farbe `farbe` (sRGB-Hex) gehört zum Material `name`.

    Liegt sie schon im Erkennungsbereich, passiert nichts außer einem Zählerstand; liegt sie nahe an einer
    gelernten Farbe, wird diese verschoben (Mittelwert nach Anzahl); sonst kommt eine neue gelernte Farbe dazu.
    Gibt {"art": "neu"|"verschmolzen"|"bekannt", "eintrag": Name} zurück."""
    from werkzeuge.blender import _farben as fb
    if ebene == "projekt" and not projekt:
        ebene = "werkstatt"
    katalog = laden(projekt)
    e = finde(katalog, name)
    ziel = e["name"] if e else name
    lab = fb.hex_zu_lab(farbe)
    ergebnis = {"art": "neu", "eintrag": ziel}

    def f(roh):
        m = roh.setdefault("material", {}).setdefault(ziel, {})
        if e is None:
            m["farbe"] = farbe
            m["herkunft"] = herkunft or "korrektur"
        liste = [dict(x) for x in (m.get("gelernt") or [])]
        # 1. nahe gelernte Farbe verschieben (Mittelwert nach Anzahl)
        for x in liste:
            if float(fb.abstand(fb.hex_zu_lab(x["farbe"]), lab)) <= LERN_ABSTAND:
                n = int(x.get("anzahl", 1))
                neu = (fb.hex_zu_lab(x["farbe"]) * n + lab) / (n + 1)
                x["farbe"] = fb.srgb_zu_hex(fb.lab_zu_srgb(neu))
                x["anzahl"] = n + 1
                ergebnis["art"] = "verschmolzen"
                break
        else:
            # 2. durch die Erkennung des Eintrags (ohne Gelerntes) schon abgedeckt?
            if e is not None:
                ohne = {**katalog, "materialien": {**katalog["materialien"], ziel: {**e, "gelernt": []}}}
                dist, _tol = fb.platz_abstand(lab, platz_aufloesen(ohne, ziel))
                if dist <= LERN_ABSTAND:
                    ergebnis["art"] = "bekannt"
                    return
            # 3. neue gelernte Farbe
            liste.append({"farbe": farbe, "anzahl": 1, "herkunft": herkunft or "korrektur",
                          **({"toleranz": float(toleranz)} if toleranz else {})})
        m["gelernt"] = liste
    _aendern(ebene, projekt, f)
    return ergebnis


# ----------------------------------------------------------------------------
# Anwenden auf eine Version
# ----------------------------------------------------------------------------
def plaetze_aus_auftrag(auftrag: dict) -> list[str]:
    """Plätze eines Auftrags: Feld `materialplaetze` (Liste), sonst Notlösung aus dem Freitext
    („Materialplätze A, B und C.“ in der Beschreibung, wie es Aufträge im Freitext oft schreiben)."""
    liste = auftrag.get("materialplaetze")
    if liste:
        return [str(p).strip() for p in liste if str(p).strip()]
    m = re.search(r"Materialpl[äa]tze\s*:?\s*([^.\n]+)", auftrag.get("beschreibung") or "")
    if not m:
        return []
    teile = re.split(r"\s*,\s*|\s+und\s+", m.group(1).strip())
    return [t.strip() for t in teile if re.fullmatch(r"[A-Za-z0-9_\-]+", t.strip())]


def _glb_extras(pfad: Path) -> dict:
    j = glb_info._json_chunk(Path(pfad))
    out = {}
    for m in j.get("materials", []):
        out[m.get("name", "")] = ((m.get("extras") or {}).get("knetomati")) or {}
    return out


def materialien_anwenden(projekt: str, bereich: str, modell: str, version: int, plaetze: list[str],
                         optionen: dict | None = None, katalog: dict | None = None, lernen_aus_auftrag: bool = True) -> dict:
    """Wendet benannte Materialplätze auf `version` an und legt eine **neue Version** an.

    Ablauf: Katalog laden → Plätze auflösen → Blender (werkzeuge/blender/materialien.py) → neue Version mit
    modell.glb, Vorschau, manifest.json (materialien, materialzuordnung) und materialzuordnung.json.
    Gibt {"version", "pfad", "zuordnung", "cluster", "warnungen", …} zurück."""
    optionen = dict(optionen or {})
    quelle = projekte.version_pfad(projekt, bereich, modell, version)
    glb_ein = quelle / "modell.glb"
    if not glb_ein.is_file():
        raise FileNotFoundError(f"modell.glb fehlt in {quelle}")
    if not plaetze:
        raise ValueError("Keine Materialplätze angegeben.")
    katalog = katalog or laden(projekt)
    aufgeloest = [platz_aufloesen(katalog, p) for p in plaetze]
    oben = projekte.lade(projekt).get("einheiten", {}).get("oben", "+Y")
    n, vdir = projekte.neue_version(projekt, bereich, modell)
    tmp = Path(tempfile.mkdtemp(prefix="materialien_"))
    try:
        konfig = tmp / "konfig.json"
        konfig.write_text(json.dumps({"plaetze": aufgeloest, "optionen": optionen}, ensure_ascii=False), encoding="utf-8")
        erg = blender.ausfuehren("materialien.py", glb_ein, vdir / "modell.glb", konfig, oben, timeout=900)
    except BaseException:
        shutil.rmtree(vdir, ignore_errors=True)   # keine halbe Version zurücklassen
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    warnungen = list(erg.get("warnungen", []))
    for p in aufgeloest:
        if p.get("unbekannt"):
            warnungen.append(f"„{p['name']}“ steht nicht im Katalog: Erkennung nur über die Zuordnung der übrigen Farben.")
    try:
        blender.vorschau(vdir / "modell.glb", vdir / "vorschau" / "ansicht", oben=oben)
    except Exception as e:  # noqa: BLE001 – Vorschau ist nicht kritisch
        warnungen.append(f"Vorschau fehlgeschlagen: {e}")
    info = glb_info.info(vdir / "modell.glb")
    try:
        alt = versionen.manifest_lesen(quelle)
    except FileNotFoundError:
        alt = {}
    herkunft = f"auftrag {modell} v{n}"
    ergebnis = {"version": n, "pfad": str(vdir), "quelle_version": int(version), "plaetze": plaetze,
                "zuordnung": erg["zuordnung"], "cluster": erg["cluster"], "warnungen": warnungen,
                "geglaettet": erg.get("geglaettet", 0), "bereiche": erg.get("bereiche")}
    d.json_schreiben(vdir / "materialzuordnung.json", ergebnis)
    manifest = dict(alt)
    manifest.update({"modell": modell, "version": n, "erstellt": d.jetzt(), "dreiecke": info["dreiecke"],
                     "masse_m": info["masse"], "materialien": info["materialien"],
                     "materialzuordnung": {"quelle_version": int(version), "plaetze": plaetze, "optionen": optionen,
                                           "anteile": {z["platz"]: z["anteil"] for z in erg["zuordnung"]},
                                           "nicht_gefunden": [z["platz"] for z in erg["zuordnung"] if not z["gefunden"]],
                                           "umfaerbbar": {z["platz"]: z["umfaerbbar"] for z in erg["zuordnung"] if z.get("umfaerbbar")},
                                           "warnungen": warnungen},
                     "dateien": {"modell.glb": d.sha256_datei(vdir / "modell.glb")}, "status": "abnahme"})
    versionen.manifest_schreiben(vdir, manifest)
    if lernen_aus_auftrag:   # unbekannte Plätze mit der gefundenen Farbe in den Projektkatalog aufnehmen
        for p, z in zip(aufgeloest, erg["zuordnung"]):
            if p.get("unbekannt") and z.get("farbe_mittel"):
                eintrag_setzen("projekt", projekt, p["name"], gruppe="unbekannt", farbe=z["farbe_mittel"],
                               erkennung=[{"farbe": z["farbe_mittel"], "toleranz": 22}], herkunft=herkunft)
    return ergebnis
