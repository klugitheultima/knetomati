"""Job-Warteschlange (Threads, ohne Qt). Ein Arbeiter, Aufträge nacheinander, GPU exklusiv."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path

from core.dienste import lizenzen
from . import blender, gpu
from .comfyui import (STANDARD_AUFLOESUNG, Abgebrochen, ComfyFehler, ComfyUI, KlartextFehler, ZeitgrenzeFehler, klartext_fehler,
                      naechste_stufe, rueckfall_hinweis, sonde_stufen, waehle_stufe)

ARTEN = ("kneten", "reduzieren", "anpassen", "vorschau", "materialien", "baugruppe", "ton")
KI_ARTEN = ("kneten", "ton")   # brauchen ComfyUI (GPU)
GPU_WARTE_S = 5
STANDARD_DREIECKE = 50000
FREMD_MB = 2048


def _dienste():
    """Dienste von W1 (spät importiert, in Tests ersetzbar)."""
    from types import SimpleNamespace
    from core.dienste import auftraege, projekte, versionen
    return SimpleNamespace(projekte=projekte, versionen=versionen, auftraege=auftraege)


def _glb_materialien(pfad: Path) -> list[str]:
    from core.dienste import glb
    return glb.info(pfad)["materialien"]


def _dienste_datei():
    from core.dienste import _datei
    return _datei


def _basis_felder(d: dict) -> dict:
    """Manifest-Felder beim Nachbessern: aus welcher Version (basis_version) und welche Änderungsarten."""
    out = {}
    if d.get("basis_version") is not None:
        out["basis_version"] = int(d["basis_version"])
    if d.get("nachbessern_arten") is not None:
        out["nachbessern_arten"] = list(d["nachbessern_arten"])
    return out


def _jetzt() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class Warteschlange:
    def __init__(self, werkstatt: Path, beobachter=None, comfy: ComfyUI | None = None):
        self.werkstatt = Path(werkstatt)
        self.beobachter = beobachter
        self.dir = self.werkstatt / "daten" / "jobs"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.comfy = comfy or ComfyUI(self.werkstatt)
        self._jobs: dict[str, dict] = {}
        self._abbruch: set[str] = set()
        self._sperre = threading.RLock()
        self._wecker = threading.Condition(self._sperre)
        self._ende = False
        self._laedt()
        self._thread = threading.Thread(target=self._arbeiter, name="knetomati-queue", daemon=True)
        self._thread.start()

    # ---------- Ablage ----------
    def _laedt(self) -> None:
        for p in sorted(self.dir.glob("*.json")):
            try:
                j = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if j.get("status") in ("wartend", "laeuft", "wartet_gpu"):
                j["status"] = "unterbrochen"
                j["meldung"] = "Programm wurde beendet, bevor der Auftrag fertig war."
                self._schreibe(j)
            self._jobs[j["id"]] = j

    def _schreibe(self, job: dict) -> None:
        p = self.dir / f"{job['id']}.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)

    def _aendere(self, job: dict, **felder) -> None:
        with self._sperre:
            job.update(felder)
            self._schreibe(job)
            kopie = json.loads(json.dumps(job))
        if self.beobachter:
            try:
                self.beobachter({"typ": "job", "job": kopie})
            except Exception:
                pass

    # ---------- Außenschnittstelle ----------
    def einreihen(self, art: str, daten: dict) -> str:
        if art not in ARTEN:
            raise ValueError(f"Unbekannte Job-Art: {art}")
        job_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        job = {"id": job_id, "art": art, "daten": daten, "status": "wartend", "meldung": "Wartet …",
               "anteil": 0.0, "erstellt": _jetzt()}
        with self._wecker:
            self._jobs[job_id] = job
            self._schreibe(job)
            self._wecker.notify_all()
        self._aendere(job)
        return job_id

    def liste(self) -> list[dict]:
        with self._sperre:
            return [json.loads(json.dumps(j)) for j in sorted(self._jobs.values(), key=lambda j: j["id"])]

    def abbrechen(self, job_id: str) -> None:
        with self._wecker:
            job = self._jobs.get(job_id)
            if not job:
                return
            if job["status"] in ("wartend", "wartet_gpu", "laeuft"):
                self._abbruch.add(job_id)
                if job["status"] == "wartend":
                    self._aendere(job, status="abgebrochen", meldung="Abgebrochen", beendet=_jetzt())
            self._wecker.notify_all()

    def beenden(self) -> None:
        """Arbeiter stoppen und ComfyUI beenden."""
        with self._wecker:
            self._ende = True
            self._wecker.notify_all()
        self._thread.join(timeout=30)
        self.comfy.stoppen()

    # ---------- Arbeiter ----------
    def _naechster(self):
        for j in sorted(self._jobs.values(), key=lambda j: j["id"]):
            if j["status"] == "wartend":
                return j
        return None

    def _arbeiter(self) -> None:
        while True:
            with self._wecker:
                while not self._ende and self._naechster() is None:
                    self._wecker.wait(timeout=2)
                if self._ende:
                    return
                job = self._naechster()
                if job["id"] in self._abbruch:
                    self._aendere(job, status="abgebrochen", meldung="Abgebrochen", beendet=_jetzt())
                    continue
            self._aendere(job, status="laeuft", meldung="Startet …", gestartet=_jetzt())
            try:
                ergebnis = getattr(self, "_job_" + job["art"])(job)
                self._aendere(job, status="fertig", meldung="Fertig", anteil=1.0, ergebnis=ergebnis, beendet=_jetzt())
            except Abgebrochen:
                self._aendere(job, status="abgebrochen", meldung="Abgebrochen", beendet=_jetzt())
                self._nach_abbruch(job)
            except Exception as e:
                traceback.print_exc()
                text = klartext_fehler(e)
                self._protokoll(job, f"Fehler: {type(e).__name__}: {e}\n{traceback.format_exc()}")
                self._aendere(job, status="fehler", meldung=text, technik=f"{type(e).__name__}: {e}"[:2000], beendet=_jetzt())
                self._auftrag_status(job, "zurueck", text)
            finally:
                with self._sperre:
                    noch_ki = any(j["status"] == "wartend" and j["art"] in KI_ARTEN for j in self._jobs.values())
                if not noch_ki and self.comfy.pid is not None:
                    self.comfy.stoppen()   # GPU wieder freigeben

    def _protokoll(self, job: dict, text: str) -> None:
        """Technik-Text ins Protokoll (werkstatt/logs/knetomati.log), nicht in die Oberfläche."""
        try:
            logdir = self.werkstatt / "logs"
            logdir.mkdir(parents=True, exist_ok=True)
            with open(logdir / "knetomati.log", "a", encoding="utf-8") as f:
                f.write(f"{_jetzt()} [{job['id']}] {text}\n")
        except OSError:
            pass

    def _soll_abbrechen(self, job: dict) -> bool:
        return job["id"] in self._abbruch or self._ende

    def _fortschritt(self, job: dict, von: float, bis: float):
        def cb(text: str, anteil: float):
            self._aendere(job, meldung=text, anteil=round(von + (bis - von) * anteil, 3))
        return cb

    def _auftrag_status(self, job: dict, status: str, notiz: str = "") -> None:
        d = job["daten"]
        if d.get("auftrag") and d.get("projekt"):
            try:
                _dienste().auftraege.status_setzen(d["projekt"], d["auftrag"], status, notiz)
            except Exception:
                pass

    def _nach_abbruch(self, job: dict) -> None:
        """Nach einem Abbruch: leere Versionsordner dieses Modells entfernen und den Auftrag nicht auf
        „In Arbeit“ hängen lassen (sonst steht er ewig dort). Mit Versionen → „Wartet auf dich“, sonst „Eingang“."""
        d = job.get("daten") or {}
        if not (d.get("projekt") and d.get("bereich") and d.get("modell")):
            return
        try:
            ds = _dienste()
            vroot = ds.projekte.modell_pfad(d["projekt"], d["bereich"], d["modell"]) / "versionen"
            for vd in sorted(vroot.glob("v*")) if vroot.is_dir() else []:
                if vd.is_dir() and not any(p.is_file() for p in vd.rglob("*")):
                    shutil.rmtree(vd, ignore_errors=True)   # nur ganz leere Ordner (keine Datei darin)
            with self._sperre:
                weitere = any(j is not job and j["status"] in ("wartend", "laeuft") and
                              (j.get("daten") or {}).get("auftrag") == d.get("auftrag") for j in self._jobs.values())
            if d.get("auftrag") and not weitere:
                a = ds.auftraege.lade(d["projekt"], d["auftrag"])
                if a.get("status") == "in_arbeit":
                    hat = any((vd / "manifest.json").is_file() for vd in vroot.glob("v*")) if vroot.is_dir() else False
                    self._auftrag_status(job, "abnahme" if hat else "eingang", "Kneten abgebrochen")
        except Exception as e:  # noqa: BLE001
            self._protokoll(job, f"Aufräumen nach Abbruch: {e}")

    # ---------- Jobarten ----------
    def _job_reduzieren(self, job):
        d = job["daten"]
        self._aendere(job, meldung="Dreiecke werden reduziert …", anteil=0.1)
        return blender.reduzieren(d["glb_ein"], d["glb_aus"], d["ziel_dreiecke"], d.get("oben", "+Y"))

    def _job_anpassen(self, job):
        d = job["daten"]
        self._aendere(job, meldung="Maße werden angepasst …", anteil=0.1)
        return blender.anpassen(d["glb_ein"], d["glb_aus"], d.get("masse", []), d.get("oben", "+Y"), d.get("einheit", "m"))

    def _job_vorschau(self, job):
        d = job["daten"]
        self._aendere(job, meldung="Vorschau wird gerendert …", anteil=0.1)
        dateien = blender.vorschau(d["glb"], d["ziel_prefix"], tuple(d.get("winkel", (30, 150))), d.get("oben", "+Y"))
        return {"dateien": [str(p) for p in dateien]}

    def _job_materialien(self, job):
        """Materialplätze auf eine vorhandene Version anwenden (neue Version, Blender, keine GPU)."""
        from core.dienste import materialien
        d = job["daten"]
        self._aendere(job, meldung="Materialien werden zugeordnet …", anteil=0.1)
        extra = {k: d[k] for k in ("geometrie_der_version", "hinweis") if d.get(k)}   # „Nur Oberfläche“ beim Nachbessern
        erg = materialien.materialien_anwenden(d["projekt"], d["bereich"], d["modell"], int(d["version"]),
                                               list(d["plaetze"]), d.get("optionen"), **extra)
        basis = _basis_felder(d)
        ds = _dienste()
        if basis:
            ds.versionen.manifest_aendern(Path(erg["pfad"]), **basis)
        out = {"version": erg["version"], "pfad": erg["pfad"], "warnungen": erg["warnungen"],
               "plaetze": erg["plaetze"], "anteile": {z["platz"]: z["anteil"] for z in erg["zuordnung"]}}
        if d.get("teile"):   # Baugruppe nachbessern: Farben auf dem Rumpf, danach dieselben Teile wieder anbauen
            from core.dienste import baugruppen
            self._aendere(job, meldung="Baugruppe wird mit denselben Teilen neu gebaut …", anteil=0.6)
            bg = baugruppen.baugruppe_bauen(d["projekt"], d["bereich"], d["modell"], erg["version"], d["teile"],
                                            fortschritt=self._fortschritt(job, 0.6, 1.0), oben=d.get("oben"))
            ds.versionen.manifest_aendern(Path(bg["pfad"]), **basis, rumpf_version=erg["version"])
            out.update({"rumpf_version": erg["version"], "version": bg["version"], "pfad": bg["pfad"], "teile": bg["teile"]})
            self._auftrag_status(job, "abnahme", f"Version v{bg['version']} zur Abnahme bereit (Farben neu, Teile wie v{d.get('basis_version')})")
        elif d.get("auftrag"):   # „Nur Oberfläche“ beim Nachbessern: Auftrag nicht auf „In Arbeit“ hängen lassen
            self._auftrag_status(job, "abnahme", f"Version v{erg['version']} zur Abnahme bereit (nur Farben neu)")
        try:   # Modellstatus im Baum mitziehen
            ds.projekte.modell_speichern(d["projekt"], d["bereich"], d["modell"], {"status": "abnahme"})
        except Exception:  # noqa: BLE001
            pass
        return out

    def _job_baugruppe(self, job):
        """Baugruppe aus einer Version bauen (Trennen, Bausteine, Zusammenbauen; Blender, keine GPU) -> neue Version.
        daten: {projekt, bereich, modell, quell_version (None = neueste), teile, auftrag?}"""
        from core.dienste import baugruppen
        d = job["daten"]
        self._aendere(job, meldung="Baugruppe wird gebaut …", anteil=0.05)
        erg = baugruppen.baugruppe_bauen(d["projekt"], d["bereich"], d["modell"], d.get("quell_version"), d["teile"],
                                         fortschritt=self._fortschritt(job, 0.05, 1.0), oben=d.get("oben"))
        self._auftrag_status(job, "abnahme", f"Baugruppe v{erg['version']} zur Abnahme bereit")
        try:   # Modellstatus im Baum mitziehen
            _dienste().projekte.modell_speichern(d["projekt"], d["bereich"], d["modell"], {"status": "abnahme"})
        except Exception:  # noqa: BLE001
            pass
        return erg

    def _job_ton(self, job):
        """Geräusch erzeugen (AU3, Stable Audio 3 Small SFX) über dieselbe ComfyUI-Instanz wie das Kneten.
        daten: siehe ``core.dienste.geraeusche.job_daten``. Abbrechen nimmt nur den eigenen Graphen zurück."""
        from core.dienste import geraeusche, stimmen
        d = job["daten"]
        if d.get("auftrag"):
            self._auftrag_status(job, "in_arbeit")

        def melden(text, anteil):
            self._aendere(job, meldung=text, anteil=round(float(anteil), 3))
        lauf = stimmen.Lauf(beobachter=melden)
        fertig = threading.Event()

        def waechter():
            while not fertig.wait(0.5):
                if self._soll_abbrechen(job):
                    lauf.abbrechen()
                    return
        threading.Thread(target=waechter, daemon=True).start()
        try:
            erg = geraeusche.job_ausfuehren(d, self.comfy, lauf)
        except stimmen.Abgebrochen as e:
            raise Abgebrochen("Abgebrochen") from e
        except Exception as e:  # noqa: BLE001
            self._protokoll(job, f"Geräusch erzeugen: {type(e).__name__}: {e}\n{traceback.format_exc()}")
            raise KlartextFehler(geraeusche.klartext(e)) from e
        finally:
            fertig.set()
        try:
            self.comfy.freigeben()   # Modelle aus der GPU entladen (ComfyUI selbst beendet der Arbeiter danach)
        except Exception:  # noqa: BLE001
            pass
        if d.get("auftrag"):
            self._auftrag_status(job, "abnahme", "Geräusch " + ", ".join(f"v{n}" for n in erg["versionen"]) + " zur Abnahme bereit")
        return erg

    def _teile_der_kette(self, ds, d: dict) -> list:
        """Teile-Spec für die Kneten-Kette: `daten["teile"]`, sonst Feld `teile` des Auftrags."""
        if d.get("teile"):
            return list(d["teile"])
        if not d.get("auftrag"):
            return []
        try:
            return list(ds.auftraege.lade(d["projekt"], d["auftrag"]).get("teile") or [])
        except Exception:  # noqa: BLE001
            return []

    def _plaetze_der_kette(self, ds, d: dict) -> list[str]:
        """Materialplätze für die Kneten-Kette: `daten["materialplaetze"]`, sonst aus dem Auftrag (Feld oder Freitext)."""
        if d.get("materialplaetze"):
            return [str(p) for p in d["materialplaetze"]]
        if not d.get("auftrag"):
            return []
        try:
            from core.dienste import materialien
            return materialien.plaetze_aus_auftrag(ds.auftraege.lade(d["projekt"], d["auftrag"]))
        except Exception:  # noqa: BLE001 – ohne lesbaren Auftrag eben keine Materialien
            return []

    def _materialschritt(self, job, ds, d: dict, vdir: Path, tmp: Path, oben: str, plaetze: list[str]) -> dict:
        """Materialien direkt auf vdir/modell.glb (keine Extra-Version). Gibt Manifest-Felder zurück.

        Scheitert der Schritt, bleibt die Version ohne Materialien; Warnung ins Manifest und ins Protokoll."""
        from core.dienste import materialien
        n = int(vdir.name.lstrip("v") or 0)
        try:
            erg = materialien.anwenden_auf_datei(d["projekt"], vdir / "modell.glb", tmp / "materialien.glb", plaetze, d.get("material_optionen"),
                                                 oben=oben)
            farben = vdir / materialien.QUELLE_DATEI   # Kopie mit Vertexfarben für „Diese Fläche = …“
            shutil.copyfile(vdir / "modell.glb", farben)
            os.replace(tmp / "materialien.glb", vdir / "modell.glb")
            namen = _glb_materialien(vdir / "modell.glb")
            felder = materialien.manifest_felder(erg, plaetze, n, namen, materialien.QUELLE_DATEI)
            _dienste_datei().json_schreiben(vdir / "materialzuordnung.json", {
                "version": n, "quelle_version": n, "plaetze": plaetze, "zuordnung": erg["zuordnung"], "cluster": erg["cluster"],
                "warnungen": erg["warnungen"], "geglaettet": erg["geglaettet"], "bereiche": erg["bereiche"]})
            try:
                materialien.katalog_ergaenzen(d["projekt"], erg, f"auftrag {d['modell']} v{n}")
            except Exception as e:  # noqa: BLE001 – Lernen ist Beigabe
                self._protokoll(job, f"Katalog ergänzen fehlgeschlagen: {e}")
            if felder["materialzuordnung"]["warnungen"]:
                self._protokoll(job, "Materialwarnungen: " + " | ".join(felder["materialzuordnung"]["warnungen"]))
            return felder
        except Exception as e:  # noqa: BLE001 – Kneten darf daran nicht scheitern
            self._protokoll(job, f"Materialschritt fehlgeschlagen: {type(e).__name__}: {e}")
            text = f"Materialien nicht angewendet: {klartext_fehler(e)}"
            return {"materialzuordnung": {"quelle_version": n, "plaetze": plaetze, "anteile": {}, "nicht_gefunden": list(plaetze),
                                          "umfaerbbar": {}, "warnungen": [text], "fehler": True}}

    def _warte_auf_gpu(self, job: dict) -> None:
        while True:
            if self._soll_abbrechen(job):
                raise Abgebrochen("Abgebrochen")
            fremd = gpu.fremde_prozesse([self.comfy.pid] if self.comfy.pid else [], FREMD_MB)
            if not fremd:
                return
            namen = ", ".join(f"{p['name'].rsplit('/', 1)[-1]} ({p['mb']} MB)" for p in fremd)
            self._aendere(job, status="wartet_gpu", meldung=f"GPU belegt durch: {namen}. Wartet …")
            time.sleep(GPU_WARTE_S)
            if job["status"] == "wartet_gpu":
                self._aendere(job, status="laeuft")

    @staticmethod
    def _eingabebild(ds, d: dict, mj: dict):
        """Reihenfolge: daten["bild"] -> modell.json „eingabe“ (Dateiname in quellen/) -> letzter
        quellen.json-Eintrag mit art „ki_eingabe“."""
        if d.get("bild"):
            return Path(d["bild"])
        qdir = ds.projekte.modell_pfad(d["projekt"], d["bereich"], d["modell"]) / "quellen"
        if mj.get("eingabe"):
            return qdir / mj["eingabe"]
        try:
            eintraege = json.loads((qdir / "quellen.json").read_text(encoding="utf-8"))
        except Exception:
            return None
        for e in reversed(eintraege):
            if e.get("art") == "ki_eingabe":
                return qdir / e["datei"]
        return None

    def _job_kneten(self, job):
        d = job["daten"]
        ds = _dienste()
        projekt, bereich, modell = d["projekt"], d["bereich"], d["modell"]
        try:
            mj = ds.projekte.modell_lade(projekt, bereich, modell) or {}
        except Exception:
            mj = {}
        einst = mj.get("einstellungen") or {}
        aufl = int(d.get("aufloesung") or einst.get("aufloesung") or STANDARD_AUFLOESUNG)
        seed = int(d.get("seed", 42))
        varianten = max(1, int(d.get("varianten") or einst.get("varianten") or 1))
        masse = d.get("masse") or []
        ziel_tris = d.get("max_dreiecke") or einst.get("max_dreiecke")
        if not ziel_tris:
            try:
                ziel_tris = ds.projekte.budget(projekt, bereich)
            except Exception:
                ziel_tris = None
        ziel_tris = int(ziel_tris or STANDARD_DREIECKE)
        bild = self._eingabebild(ds, d, mj)
        oben = d.get("oben") or ds.projekte.lade(projekt).get("einheiten", {}).get("oben", "+Y")
        if bild is None or not bild.is_file():
            raise FileNotFoundError(f"Eingabebild fehlt: {bild}")

        self._auftrag_status(job, "in_arbeit")
        self._warte_auf_gpu(job)
        ergebnisse = []
        for i in range(varianten):   # Prototyp: Varianten = nur anderer Seed, je eine eigene Version
            von, bis = i / varianten, (i + 1) / varianten
            ergebnisse.append(self._eine_variante(job, ds, d, bild, seed + i, aufl, ziel_tris, masse, oben, von, bis))
        self.comfy.freigeben()   # Modelle aus der GPU entladen
        teile = self._teile_der_kette(ds, d)
        if teile:   # Baugruppe aus der letzten Variante (Blender, keine GPU); scheitert sie, bleibt die KI-Version
            from core.dienste import baugruppen
            self._aendere(job, meldung="Baugruppe wird gebaut …", anteil=0.97)
            try:
                bg = baugruppen.baugruppe_bauen(projekt, bereich, modell, ergebnisse[-1]["version"], teile, oben=oben)
                if _basis_felder(d):
                    ds.versionen.manifest_aendern(Path(bg["pfad"]), **_basis_felder(d), rumpf_version=ergebnisse[-1]["version"])
                ergebnisse.append({**ergebnisse[-1], "version": bg["version"], "pfad": bg["pfad"], "dreiecke": bg["dreiecke"],
                                   "masse_m": bg["masse_m"], "teile": bg["teile"]})
            except Exception as e:  # noqa: BLE001
                self._protokoll(job, f"Baugruppe fehlgeschlagen: {type(e).__name__}: {e}")
                ergebnisse[-1] = {**ergebnisse[-1], "hinweis": (ergebnisse[-1].get("hinweis", "") + " Baugruppe nicht gebaut: "
                                                                 + klartext_fehler(e)).strip()}
        letzte = dict(ergebnisse[-1])
        self._auftrag_status(job, "abnahme", "Version " + ", ".join(f"v{e['version']}" for e in ergebnisse) + " zur Abnahme bereit")
        try:   # Modellstatus im Baum mitziehen
            ds.projekte.modell_speichern(d["projekt"], d["bereich"], d["modell"], {"status": "abnahme"})
        except Exception:  # noqa: BLE001
            pass
        letzte["versionen"] = [e["version"] for e in ergebnisse]
        return letzte

    def _eine_variante(self, job, ds, d, bild, seed, aufl, ziel_tris, masse, oben, von, bis) -> dict:
        projekt, bereich, modell = d["projekt"], d["bereich"], d["modell"]
        def stufe(x):
            return round(von + (bis - von) * x, 3)
        n, vdir = ds.projekte.neue_version(projekt, bereich, modell)
        tmp = self.dir / (f"{job['id']}_tmp{n}")
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            if not self.comfy.laeuft():
                self._aendere(job, meldung="KI-Motor startet …", anteil=stufe(0.02))
                self.comfy.starten()
            roh = tmp / "roh.glb"
            aufl_ist, rueckfall = aufl, []
            if aufl > 512:   # Vorab prüfen, ob die Zahl aktiver Voxel in den Grafikspeicher passt
                self._aendere(job, meldung="Prüfe, ob das Motiv in den Grafikspeicher passt …", anteil=stufe(0.04))
                try:
                    zahlen = self.comfy.sonde(bild, sonde_stufen(aufl), seed, lambda: self._soll_abbrechen(job))
                except Abgebrochen:
                    raise
                except Exception as e:  # noqa: BLE001 – Vorprüfung ist nur Zusatz
                    self._protokoll(job, f"Vorprüfung fehlgeschlagen: {e}")
                    zahlen = {}
                if zahlen:
                    aufl_ist, grund = waehle_stufe(aufl, zahlen)
                    self._protokoll(job, f"Vorprüfung aktive Voxel {zahlen} -> Stufe {aufl_ist}")
                    if aufl_ist != aufl:
                        rueckfall.append({"von": aufl, "auf": aufl_ist, "art": "voxel", "grund": grund})
                        self._aendere(job, meldung=f"Motiv ist sehr detailreich – rechne mit Stufe {aufl_ist} …", anteil=stufe(0.05))
            while True:
                try:
                    ki = self.comfy.bild_zu_3d(bild, roh, aufloesung=aufl_ist, seed=seed,
                                               fortschritt=self._fortschritt(job, stufe(0.05), stufe(0.75)),
                                               abbrechen=lambda: self._soll_abbrechen(job))
                    break
                except Abgebrochen:
                    raise
                except Exception as e:  # noqa: BLE001 – ComfyFehler (u. a. CUDA-OOM, Zeitgrenze) oder Verbindungsabbruch
                    tiefer = naechste_stufe(aufl_ist)
                    self._protokoll(job, f"Stufe {aufl_ist} fehlgeschlagen: {e}")
                    if tiefer is None or not isinstance(e, (ComfyFehler, RuntimeError)):
                        raise
                    art = "zeit" if isinstance(e, ZeitgrenzeFehler) else "speicher"
                    rueckfall.append({"von": aufl_ist, "auf": tiefer, "art": art, "grund": str(e)[:300]})
                    self._aendere(job, meldung=f"Grafikspeicher reicht nicht – neuer Versuch mit Stufe {tiefer} …", anteil=stufe(0.05))
                    if art == "zeit":   # ausgelagerter Lauf lässt sich nicht sauber unterbrechen: ComfyUI neu starten
                        self.comfy.stoppen()
                    else:
                        try:
                            self.comfy.freigeben()
                        except Exception:  # noqa: BLE001
                            pass
                    aufl_ist = tiefer
                    if not self.comfy.laeuft():
                        self.comfy.starten()
            self.comfy.freigeben()
            self._aendere(job, meldung="Maße werden angepasst …", anteil=stufe(0.78))
            ang = blender.anpassen(roh, tmp / "angepasst.glb", masse, oben)
            self._aendere(job, meldung=f"Reduziere auf {ziel_tris} Dreiecke …", anteil=stufe(0.85))
            blender.reduzieren(tmp / "angepasst.glb", vdir / "modell.glb", ziel_tris, oben)
            plaetze = self._plaetze_der_kette(ds, d)
            material_felder: dict = {}
            if plaetze:   # nach reduzieren, vor vorschau (reduzieren/anpassen schreiben keine extras)
                self._aendere(job, meldung="Materialien werden zugeordnet …", anteil=stufe(0.89))
                material_felder = self._materialschritt(job, ds, d, vdir, tmp, oben, plaetze)
            self._aendere(job, meldung="Vorschau wird gerendert …", anteil=stufe(0.93))
            (vdir / "vorschau").mkdir(exist_ok=True)
            blender.vorschau(vdir / "modell.glb", vdir / "vorschau" / "ansicht", oben=oben)
            info = blender.messen(vdir / "modell.glb", oben)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        try:
            eingabe = str(bild.relative_to(ds.projekte.modell_pfad(projekt, bereich, modell)))
        except ValueError:
            eingabe = bild.name
        manifest = {
            "modell": modell, "version": n, "quelle": "ki", "erstellt": _jetzt(), "eingaben": [eingabe],
            "parameter": {"aufloesung": aufl_ist, "aufloesung_gewuenscht": aufl, "seed": seed, "max_dreiecke": ziel_tris, "dauer_s": ki["dauer_s"],
                          "vram_spitze_mb": ki["vram_spitze_mb"], "skalierfaktor": ang.get("faktor")},
            "dreiecke": info["dreiecke"], "masse_m": info["masse_m"], "materialien": info["materialien"],
            "lizenz": lizenzen.fuer_version(ds.projekte.modell_pfad(projekt, bereich, modell), [eingabe],
                                            ["DINOv3-Lizenz (Meta) für Erzeugung genutzt"]),
            "anweisung": d.get("anweisung") or "",
            "hinweise": [h for h in [rueckfall_hinweis(aufl, aufl_ist, rueckfall)] if h] + list(ang.get("hinweise") or []),
            "massanpassung": {"achsenfaktoren": ang.get("achsenfaktoren"), "einzeln": bool(ang.get("achsen_einzeln")),
                              "verzerrt": bool(ang.get("verzerrt")), "gedreht_90": bool(ang.get("gedreht_90")),
                              "hinweise": list(ang.get("hinweise") or [])},
            "rueckfall": rueckfall,
            "dateien": {"modell.glb": _sha256(vdir / "modell.glb")}, "status": "abnahme",
        }
        manifest.update(_basis_felder(d))
        if material_felder:
            manifest.update(material_felder)
            if material_felder["materialzuordnung"].get("fehler"):   # nur der Ausfall gehört in die Hinweise, nicht jede Warnung
                manifest["hinweise"] += list(material_felder["materialzuordnung"]["warnungen"])
        ds.versionen.manifest_schreiben(vdir, manifest)
        return {"version": n, "pfad": str(vdir), "dreiecke": info["dreiecke"], "masse_m": info["masse_m"],
                "dauer_s": ki["dauer_s"], "vram_spitze_mb": ki["vram_spitze_mb"],
                "aufloesung": aufl_ist, "hinweis": " ".join(manifest["hinweise"]), "masse_verzerrt": manifest["massanpassung"]["verzerrt"]}
