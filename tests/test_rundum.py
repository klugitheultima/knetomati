"""360°-Fotos: nur künstliche Bilder (Gitter-Equirect, aus bekannter Szene erzeugtes Doppel-Fischauge)."""
import json
import math

import numpy as np
import pytest
from PIL import Image

import mcp_server
from core.dienste import lizenzen, projekte, rundum

W, H = 1920, 960          # Doppel-Fischauge: zwei Kreise à 960 px
RADIUS = 470.0
FOV = 200.0


def textur(d: np.ndarray) -> np.ndarray:
    """Glatte, nahtlose Farbtextur auf der Kugel (aus der Richtung berechnet, kein Equirect-Rand)."""
    x, y, z = d[:, 0], d[:, 1], d[:, 2]
    r = 128 + 70 * np.sin(6 * x + 1.0) * np.cos(5 * y) + 40 * np.sin(9 * z + 2 * y)
    g = 128 + 70 * np.cos(7 * y + 0.5) * np.sin(4 * z + 1) + 30 * np.cos(11 * x)
    b = 128 + 60 * np.sin(5 * z - 3 * x) + 50 * np.cos(8 * y + z)
    return np.clip(np.stack([r, g, b], axis=1), 0, 255)


def streifen(d: np.ndarray) -> np.ndarray:
    """Senkrechte Streifen (wie Hauskanten) um den Horizont, oben Himmel, unten Boden."""
    lon = np.arctan2(d[:, 0], d[:, 2])
    lat = np.degrees(np.arcsin(np.clip(d[:, 1], -1, 1)))
    wand = np.where(np.sin(lon * 36) > 0, 210.0, 60.0)
    v = np.where(lat > 35, 200.0, np.where(lat < -10, 110.0, wand))
    return np.repeat(v[:, None], 3, axis=1)


def doppel_fischauge(szene, horizont=(0.0, 0.0), dreh_b=(0.0, 0.0, 0.0)) -> np.ndarray:
    """Erzeugt ein Doppel-Fischauge nach demselben Linsenmodell, das rundum.py zurückrechnet."""
    p = {"fov": FOV, "horizont": {"pitch": horizont[0], "roll": horizont[1]},
         "linsen": [{"cx": W / 4 - 0.5, "cy": H / 2 - 0.5, "radius": RADIUS},
                    {"cx": 3 * W / 4 - 0.5, "cy": H / 2 - 0.5, "radius": RADIUS,
                     "yaw": dreh_b[0], "pitch": dreh_b[1], "roll": dreh_b[2]}]}
    fa = rundum._Fischauge(np.zeros((1, 1, 3), np.uint8), p)
    out = np.zeros((H, W, 3), np.uint8)
    ys, xs = np.mgrid[0:H, 0:W // 2].astype(np.float32)
    for i, (t, cx, cy, f, _) in enumerate(fa.linsen):
        dx, dy = xs + i * W // 2 - cx, -(ys - cy)
        r = np.hypot(dx, dy)
        theta = r / f
        innen = r <= RADIUS
        phi = np.arctan2(dy, dx)
        v = np.stack([np.sin(theta) * np.cos(phi), np.sin(theta) * np.sin(phi), np.cos(theta)], -1).reshape(-1, 3)
        werte = szene(v @ t).reshape(H, W // 2, 3)       # Linse → Welt: t ist orthogonal, t^T = t^-1
        teil = out[:, i * W // 2:(i + 1) * W // 2]
        teil[innen] = np.round(werte[innen]).astype(np.uint8)
    return out


def gitter_equirect(w=1440, h=720) -> np.ndarray:
    eq = np.full((h, w, 3), 90, np.uint8)
    eq[:, :, 2] = np.linspace(40, 220, h, dtype=np.uint8)[:, None]
    for lon in range(-180, 180, 30):
        x = int((lon + 180) / 360 * w)
        eq[:, x:x + 3] = (255, 255, 0)
    for lat in range(-60, 90, 30):
        y = int((90 - lat) / 180 * h)
        eq[y:y + 3, :] = (255, 0, 255)
    return eq


def speichern(arr, pfad):
    Image.fromarray(arr).save(pfad, quality=95)
    return pfad


@pytest.fixture
def fischauge_datei(tmp_path):
    return speichern(doppel_fischauge(textur), tmp_path / "rund.jpg")


def test_gitter_equirect_format_und_ansicht(tmp_path):
    p = speichern(gitter_equirect(), tmp_path / "gitter.png")
    assert rundum.format_erkennen(p)["format"] == "equirect"
    a = rundum.Aufnahme(p)
    assert a.parameter is None
    # Ansicht genau auf eine Gitterlinie (lon 30°): Mittelspalte gelb, senkrecht durchgehend
    v = a.ansicht(yaw=30.6, pitch=0, fov=60, breite=201, hoehe=201).astype(int)
    mitte = v[20:180, 98:103]
    gelb = (mitte[..., 0] > 200) & (mitte[..., 1] > 200) & (mitte[..., 2] < 150)
    assert gelb.any(axis=1).mean() > 0.95
    # Breitenkreis lat 0 liegt bei pitch 0 auf der Bildmitte (waagerecht)
    zeile = v[95:106, 10:190]
    lila = (zeile[..., 0] > 200) & (zeile[..., 1] < 100)
    assert lila.any(axis=0).mean() > 0.9
    # Equirect-Quelle wird unverändert zurückgegeben
    assert a.equirect().shape == (720, 1440, 3)


def test_unbekanntes_format(tmp_path):
    p = speichern(np.full((300, 400, 3), 128, np.uint8), tmp_path / "flach.jpg")
    assert rundum.format_erkennen(p)["format"] == "unbekannt"
    with pytest.raises(ValueError):
        rundum.Aufnahme(p)


def test_fischauge_erkennen_und_kreise(fischauge_datei):
    info = rundum.format_erkennen(fischauge_datei)
    assert info["format"] == "doppel_fischauge" and "kalibrierung" not in info
    kreise = rundum.kreise_schaetzen(rundum.lesen(fischauge_datei))
    for k, cx in zip(kreise, (W / 4, 3 * W / 4)):
        assert abs(k["cx"] - cx) < 3 and abs(k["cy"] - H / 2) < 3 and abs(k["radius"] - RADIUS) < 4


def test_rueckweg_equirect_stimmt(fischauge_datei):
    a = rundum.Aufnahme(fischauge_datei, parameter={"horizont": {"pitch": 0, "roll": 0}})
    p = a.parameter
    assert p["herkunft"].startswith("aus_bild_geschaetzt")
    assert abs(p["fov"] - FOV) < 2.0, p
    assert p["optimiert"]["fehler_nachher"] <= p["optimiert"]["fehler_vorher"]
    eq = a.equirect(720).astype(np.float32)
    soll = textur(rundum._richtungen_equirect(720, 360, 0, 360)).reshape(360, 720, 3)
    band = slice(40, 320)                       # Pole ausgenommen
    fehler = np.abs(eq[band] - soll[band]).mean()
    assert fehler < 6.0, fehler
    # Naht (lon ±90°) nicht schlechter als der Rest
    naht = np.abs(eq[band, 170:190] - soll[band, 170:190]).mean()
    assert naht < 8.0, naht


def test_falsches_fov_wird_gefunden(fischauge_datei):
    bild = rundum.lesen(fischauge_datei)
    start = rundum.parameter_schaetzen(bild, fov=190.0)
    besser = rundum.naht_optimieren(bild, start, faktor=2)
    assert abs(besser["fov"] - FOV) < 2.0, besser["fov"]
    assert besser["optimiert"]["fehler_nachher"] < besser["optimiert"]["fehler_vorher"]


def test_verdrehte_linse_wird_ausgeglichen(tmp_path):
    p = speichern(doppel_fischauge(textur, dreh_b=(0.8, -0.6, 0.7)), tmp_path / "dreh.jpg")
    bild = rundum.lesen(p)
    q = rundum.naht_optimieren(bild, rundum.parameter_schaetzen(bild, fov=FOV), faktor=2)
    b = q["linsen"][1]
    assert abs(b["yaw"] - 0.8) < 0.35 and abs(b["pitch"] + 0.6) < 0.35 and abs(b["roll"] - 0.7) < 0.35, b


def test_horizont_wird_geschaetzt(tmp_path):
    p = speichern(doppel_fischauge(streifen, horizont=(6.0, -4.0)), tmp_path / "schief.jpg")
    bild = rundum.lesen(p)
    start = rundum.parameter_schaetzen(bild, fov=FOV)
    q = rundum.horizont_schaetzen(bild, start)
    hz = q["horizont"]
    assert abs(hz["pitch"] - 6.0) < 1.5 and abs(hz["roll"] + 4.0) < 1.5, hz
    assert hz["wertung_nachher"] > hz["wertung_vorher"]


def test_insp_mit_kalibrierung(tmp_path):
    jpg = tmp_path / "roh.jpg"
    speichern(doppel_fischauge(textur), jpg)
    s = W * 2 / W  # Kalibrierung gilt für doppelte Auflösung
    kal = (f"2_{RADIUS * s:.3f}_{(W / 4 - 0.5) * s:.3f}_{(H / 2 - 0.5) * s:.3f}_0.100_-0.050_90.400_"
           f"{RADIUS * s:.3f}_{(3 * W / 4 - 0.5) * s:.3f}_{(H / 2 - 0.5) * s:.3f}_-0.100_0.050_90.000_{W * 2}_{H * 2}_1155")
    koerper = b"\x00" * 100 + kal.encode() + b"\x00" * 50
    laenge = len(koerper) + 40
    insp = tmp_path / "IMG_TEST.insp"
    insp.write_bytes(jpg.read_bytes() + koerper + laenge.to_bytes(4, "little") + (3).to_bytes(4, "little")
                     + rundum._INSP_MAGIE)
    info = rundum.format_erkennen(insp)
    assert info["container"] == "insp (JPEG)" and info["format"] == "doppel_fischauge"
    l0, l1 = info["kalibrierung"]["linsen"]
    assert abs(l0["radius"] - RADIUS) < 0.01 and abs(l1["cx"] - (3 * W / 4 - 0.5)) < 0.01
    a = rundum.Aufnahme(insp, parameter={"horizont": {"pitch": 0, "roll": 0}})
    assert a.parameter["herkunft"].startswith("werkskalibrierung")
    # Kein JPEG im .insp → klarer Fehler
    kaputt = tmp_path / "kaputt.insp"
    kaputt.write_bytes(b"INSV" + b"\x00" * 100)
    with pytest.raises(ValueError):
        rundum.format_erkennen(kaputt)


def test_vorschlaege(tmp_path):
    r = rundum.vorschlag_rundherum()
    assert len(r) == 8 and [v["yaw"] for v in r] == [0, 45, 90, 135, 180, -135, -90, -45]
    # Fassade: Streifen nur rechts (yaw 60–120°)
    eq = np.full((512, 1024, 3), 150, np.uint8)
    for x in range(int((60 + 180) / 360 * 1024), int((120 + 180) / 360 * 1024), 12):
        eq[180:300, x:x + 5] = 20
    a = rundum.Aufnahme(speichern(eq, tmp_path / "fassade.png"))
    f = rundum.vorschlag_fassade(a)
    assert abs(f[0]["yaw"] - 90) < 25 and f[0]["wertung"] == 1.0


def test_ausschneiden_und_als_quelle(fischauge_datei, werkstatt_tmp):
    neu = {"horizont": {"pitch": 0, "roll": 0}}
    out = rundum.ansichten_ausschneiden(fischauge_datei, [{"yaw": 90, "pitch": 5, "fov": 70, "breite": 320, "hoehe": 240}],
                                        parameter=neu)
    assert len(out) == 1 and Image.open(out[0]["pfad"]).size == (320, 240)
    assert str(werkstatt_tmp) in out[0]["pfad"]
    pid = projekte.anlegen("Knet-Labor", "dateien")["id"]
    b = projekte.bereich_anlegen(pid, "Rundum")
    m = projekte.modell_anlegen(pid, b, "Fassade")
    e = rundum.als_quelle(pid, b, m, fischauge_datei, {"yaw": -90, "pitch": 10, "fov": 80, "breite": 256}, parameter=neu)
    assert e["art"] == "ki_eingabe" and e["lizenz"] == "eigen" and e["herkunft"] == rundum.HERKUNFT
    assert e["rundum"]["ausschnitt"] == {"yaw": -90.0, "pitch": 10.0, "fov": 80.0, "breite": 256, "hoehe": 256, "roll": 0.0,
                                         "versatz": 0.0}
    assert e["rundum"]["stitch"]["fov"] > 180 and e["original"] == "rund.jpg"
    md = projekte.modell_pfad(pid, b, m)
    qj = json.loads((md / "quellen" / "quellen.json").read_text())
    assert [q["art"] for q in qj] == ["referenz", "ki_eingabe"]
    assert projekte.modell_lade(pid, b, m)["eingabe"] == e["datei"]
    assert lizenzen.aus_quellen(md) == []
    # zweite Ansicht: Equirect wird nicht noch einmal abgelegt
    rundum.als_quelle(pid, b, m, fischauge_datei, vorschlag="rundherum", parameter=neu, als_eingabe=False)
    qj = json.loads((md / "quellen" / "quellen.json").read_text())
    assert [q["art"] for q in qj] == ["referenz", "ki_eingabe", "ki_eingabe"]
    assert projekte.modell_lade(pid, b, m)["eingabe"] == e["datei"]


def test_mcp_rundum(fischauge_datei):
    def aufruf(name, **args):
        return mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                  "params": {"name": name, "arguments": args}})["result"]
    neu = {"horizont": {"pitch": 0, "roll": 0}}
    r = aufruf("rundum_ansehen", pfad=str(fischauge_datei), parameter=neu)
    assert not r.get("isError"), r
    info = json.loads(r["content"][0]["text"])
    assert info["format"] == "doppel_fischauge" and len(info["fassade_vorschlaege"]) >= 1
    assert [c["type"] for c in r["content"]] == ["text", "image", "image"]
    r = aufruf("rundum_ansicht_ausschneiden", pfad=str(fischauge_datei), parameter=neu,
               ansichten=[{"yaw": y, "fov": 90, "breite": 96} for y in (0, 120, -120)])
    assert len(json.loads(r["content"][0]["text"])) == 3 and len(r["content"]) == 4
    pid = projekte.anlegen("Labor", "dateien")["id"]
    b = projekte.bereich_anlegen(pid, "Rundum")
    m = projekte.modell_anlegen(pid, b, "Haus")
    r = aufruf("rundum_als_quelle", projekt=pid, bereich=b, modell=m, pfad=str(fischauge_datei),
               ansicht={"yaw": 0, "pitch": 0, "fov": 90, "breite": 128}, parameter=neu)
    assert not r.get("isError") and json.loads(r["content"][0]["text"])["rundum"]["ausschnitt"]["fov"] == 90
    assert aufruf("rundum_ansehen", pfad="/gibt/es/nicht.insp")["isError"]
    assert aufruf("rundum_ansicht_ausschneiden", pfad=str(fischauge_datei), vorschlag="quatsch")["isError"]


def test_drehung_ist_orthogonal():
    m = rundum._drehung(30, -20, 10)
    assert np.allclose(m @ m.T, np.eye(3), atol=1e-9)
    d = rundum._richtungen_ansicht(90, 0, 60, 3, 3)[4]
    assert np.allclose(d, [1, 0, 0], atol=1e-6)
    assert math.isclose(float(np.linalg.norm(d)), 1.0, rel_tol=1e-6)
