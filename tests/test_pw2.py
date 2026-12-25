"""PW2: Maßtoleranz ±10 % in der Prüfliste, Prüfbilder/Vorschau ohne Clip-Pose (oder mit gewählter Pose),
glatte Schattierung mit Winkelgrenze in ``schaden.objekt_verformen``."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from core.dienste import auftraege, versionen
from tests import demo_glb
from tests.test_kern import _modell_mit_version

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import pruefbilder as PB  # noqa: E402


# ---------------------------------------------------------------------------------------------------------------------
# 1) Maße: ±10 %, wenn der Auftrag nichts anderes sagt

def _mass(pl, was="hoehe"):
    return next(x for x in pl if x["punkt"] == f"Maß {was}")


def test_masse_mit_zehn_prozent_toleranz(tmp_path):
    pid, b, m, n, vp = _modell_mit_version(tmp_path)            # Höhe 8,0 m
    a = {"masse": [{"was": "hoehe", "wert": 8.6, "einheit": "m", "art": "genau"}]}     # −7 %
    p = _mass(versionen.pruefliste(pid, a, vp))
    assert p["ok"] is True and "±10 %" in p["text"]
    a["masse"][0]["wert"] = 9.0                                 # −11 %
    assert _mass(versionen.pruefliste(pid, a, vp))["ok"] is False
    # eigene Toleranz je Maß oder für den ganzen Auftrag (Anteil oder Prozent)
    a["masse"][0].update(wert=8.6, toleranz=0.02)
    assert _mass(versionen.pruefliste(pid, a, vp))["ok"] is False
    a["masse"][0].pop("toleranz")
    a["mass_toleranz"] = "15 %"
    a["masse"][0]["wert"] = 9.2
    p = _mass(versionen.pruefliste(pid, a, vp))
    assert p["ok"] is True and "±15 %" in p["text"]


def test_masse_hoechstens_und_grundriss_mit_toleranz(tmp_path):
    pid, b, m, n, vp = _modell_mit_version(tmp_path, masse=(1.0, 8.0, 2.0))
    a = {"masse": [{"was": "hoehe", "wert": 7.5, "art": "hoechstens"},
                   {"was": "grundriss", "wert": 2.1, "wert2": 1.05, "art": "genau"}]}
    pl = versionen.pruefliste(pid, a, vp)
    assert _mass(pl)["ok"] is True and _mass(pl, "grundriss")["ok"] is True
    a["masse"][0]["wert"] = 7.0                                 # 8,0 > 7,7
    assert _mass(versionen.pruefliste(pid, a, vp))["ok"] is False


def test_masse_aus_gespeichertem_auftrag(tmp_path):
    pid, b, m, n, vp = _modell_mit_version(tmp_path)
    auftraege.anlegen(pid, {"titel": "Turm", "bereich": b, "masse": [{"was": "hoehe", "wert": 7.4, "einheit": "m"}]})
    assert _mass(versionen.pruefliste(pid, "turm", vp))["ok"] is True          # +8 %


# ---------------------------------------------------------------------------------------------------------------------
# 2) Prüfbilder: Animationen weg, Pose wählbar

def test_sichtbare_kopie_ohne_animationen(tmp_path):
    q = demo_glb.fahrzeug(tmp_path / "f.glb")
    assert PB._lesen(q)[0].get("animations")
    k = PB.sichtbare_kopie(q, tmp_path / "k.glb")
    assert "animations" not in PB._lesen(k)[0]


def test_pose_zustand_formen():
    assert PB.pose_zustand("Senken") == {"art": "clip", "clip": "Senken", "stelle": "ende"}
    assert PB.pose_zustand({"clip": "Senken", "zeit": 0.5})["art"] == "clip"
    assert PB.pose_zustand({"gelenke": {"Turm": 90}})["art"] == "gelenke"
    with pytest.raises(ValueError):
        PB.pose_zustand({"art": "schaden", "knoten": "X"})


def test_pruefbilder_mit_pose_ohne_rendern(tmp_path):
    q = demo_glb.fahrzeug(tmp_path / "f.glb")
    ruhe = PB.pruefbilder(q, tmp_path / "a", name="ruhe", rendern=False)
    gedreht = PB.pruefbilder(q, tmp_path / "b", name="pose", rendern=False, pose={"gelenke": {"Turm": 90}})
    assert ruhe["pose"] is None and gedreht["pose"]["art"] == "gelenke"
    assert ruhe["huelle"] != gedreht["huelle"]                  # Turm samt Rohr um 90° gedreht
    with pytest.raises(ValueError):
        PB.pruefbilder(q, tmp_path / "c", rendern=False, pose="GibtsNicht")


def _nur_sichtbare():
    """``vorschau._nur_sichtbare`` ohne das Skript zu starten (vorschau.py rendert beim Import)."""
    import ast
    import os
    baum = ast.parse((PROG / "werkzeuge" / "blender" / "vorschau.py").read_text(encoding="utf-8"))
    fn = next(k for k in baum.body if isinstance(k, ast.FunctionDef) and k.name == "_nur_sichtbare")
    ns = {"os": os}
    exec(compile(ast.Module([fn], []), "vorschau.py", "exec"), ns)
    return ns["_nur_sichtbare"]


def test_vorschau_kopie_ohne_animationen(tmp_path):
    nur_sichtbare = _nur_sichtbare()
    q = demo_glb.fahrzeug(tmp_path / "f.glb")
    k = nur_sichtbare(str(q), str(tmp_path))
    assert k != str(q) and "animations" not in PB._lesen(k)[0]
    ohne = tmp_path / "o.glb"
    j, rest = PB._lesen(q)
    j.pop("animations")
    PB._schreiben(ohne, j, rest)
    assert nur_sichtbare(str(ohne), str(tmp_path)) == str(ohne)     # nichts zu tun: Datei selbst


# ---------------------------------------------------------------------------------------------------------------------
# 3) schaden.objekt_verformen: glatt mit Winkelgrenze

_SKRIPT = r'''
import json, sys
sys.path.insert(0, sys.argv[sys.argv.index("--") + 1])
import bpy
import schaden
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=2.0)
o = bpy.context.object
spec = json.loads(sys.argv[sys.argv.index("--") + 2])
erg = schaden.objekt_verformen(o, spec, "+Y")
me = o.data
scharf = me.attributes.get("sharp_edge")
scharf_n = sum(1 for d in scharf.data if d.value) if scharf else 0
glatt = me.attributes.get("sharp_face")
flach_n = sum(1 for d in glatt.data if d.value) if glatt else (0 if all(p.use_smooth for p in me.polygons) else -1)
print("ERGEBNIS " + json.dumps({"erg": erg, "kanten": len(me.edges), "scharf": scharf_n, "flach": flach_n,
                                "flaechen": len(me.polygons), "uv": len(me.uv_layers)}))
'''


def _blender_lauf(tmp_path, spec):
    from core.motoren import blender
    exe = blender.blender_bin()
    if not exe:
        pytest.skip("Blender nicht gefunden")
    s = tmp_path / "lauf.py"
    s.write_text(_SKRIPT)
    r = subprocess.run([exe, "-b", "--factory-startup", "-noaudio", "--python", str(s), "--",
                        str(PROG / "werkzeuge" / "blender"), json.dumps(spec)], capture_output=True, text=True,
                       timeout=300)
    zeile = next((z for z in r.stdout.splitlines() if z.startswith("ERGEBNIS ")), None)
    assert zeile, r.stdout[-2000:] + r.stderr[-2000:]
    return json.loads(zeile[9:])


def test_verformen_glatt_mit_winkelgrenze(tmp_path):
    ops = [{"art": "eindruecken", "punkt": "vorn", "radius": 0.8, "tiefe": 0.15}]
    d = _blender_lauf(tmp_path, {"seed": 2, "operationen": ops, "glatt_winkel": 35})
    assert d["erg"]["glatt_winkel"] == 35 and d["erg"]["dreiecke"] > d["erg"]["dreiecke_vorher"]
    assert d["flach"] == 0                                      # alle Flächen glatt
    assert 12 <= d["scharf"] < d["kanten"]                      # Würfelkanten (90°) hart, Dellenschnitte weich
    assert d["uv"] == 1                                         # UV bleibt (Textur vorher gebacken)
    ohne = _blender_lauf(tmp_path, {"seed": 2, "operationen": ops})
    assert ohne["erg"]["glatt_winkel"] is None and ohne["flach"] != 0


def test_verformen_glatt_winkel_ungueltig(tmp_path):
    d = None
    with pytest.raises(AssertionError):
        d = _blender_lauf(tmp_path, {"operationen": [], "glatt_winkel": 400})
    assert d is None
