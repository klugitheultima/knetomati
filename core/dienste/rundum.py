"""Rundum-Fotos (360°) als Eingabe: Format erkennen, Doppel-Fischauge entzerren, Ansichten ausschneiden,
eine Ansicht als Quelle in ein Modell übernehmen. Kein Qt, nur numpy und Pillow.

Koordinaten (Welt = Kamera nach Horizont-Korrektur): x rechts, y oben, z vorne.
yaw 0° = Blick der vorderen Linse (Bildmitte des Equirects), yaw +90° = rechts; pitch +° = nach oben.

Formate:
- ``equirect``: 2:1-Panorama (fertig gestitcht).
- ``doppel_fischauge``: zwei Fischaugen-Kreise nebeneinander (z. B. ungestitchte Kamera-Rohbilder).
  Linse A (links) blickt nach vorne, Linse B (rechts) nach hinten; beide aufrecht.
- ``.insp``-Dateien sind intern JPEG mit angehängtem Metadaten-Block; daraus wird – wenn vorhanden – die
  Werkskalibrierung (Kreismitte, Radius) gelesen.

Linsenmodell: äquidistant (r = f · θ), Bildkreis-Radius ↔ halbes Sichtfeld (``fov``/2).
"""
from __future__ import annotations

import io
import math
import re
from copy import deepcopy
from pathlib import Path

import numpy as np

from core import pfade
from core.dienste import _datei as d

FORMATE = ("equirect", "doppel_fischauge", "unbekannt")
_INSP_MAGIE = b"8db42d694ccc418790edff439fe026bf"
_STANDARD = {"modell": "equidistant", "fov": 200.0, "naht": 4.0,
             "horizont": {"pitch": 0.0, "roll": 0.0}}
_ZEILEN_JE_BLOCK = 256
HERKUNFT = "eigene Aufnahme (360°-Kamera)"


# ---------------------------------------------------------------- Lesen und Format

def lesen(pfad) -> np.ndarray:
    """Bild als RGB-uint8-Array (auch .insp, das intern ein JPEG ist)."""
    from PIL import Image
    with Image.open(Path(pfad)) as im:
        im.load()
        return np.asarray(im.convert("RGB"))


def _ist_jpeg(pfad) -> bool:
    with open(pfad, "rb") as f:
        return f.read(3) == b"\xff\xd8\xff"


def insp_kalibrierung(pfad, breite: int | None = None) -> dict | None:
    """Werkskalibrierung aus dem Metadaten-Anhang (Zeichenkette ``2_R_cx_cy_yaw_pitch_roll_R_cx_cy_…_W_H``).

    Gibt Linsenmitten und -radien auf ``breite`` umgerechnet zurück (Standard: Bildbreite laut Kalibrierung)."""
    p = Path(pfad)
    groesse = p.stat().st_size
    with open(p, "rb") as f:
        f.seek(max(0, groesse - 40))
        ende = f.read()
        if len(ende) < 40 or _INSP_MAGIE not in ende:
            return None
        laenge = int.from_bytes(ende[:4], "little")
        if not 40 < laenge <= groesse:
            return None
        f.seek(groesse - laenge)
        rest = f.read(laenge)
    for m in re.finditer(rb"2_(-?\d+\.\d+_){12}\d+_\d+", rest):
        teile = m.group().decode().split("_")
        try:
            z = [float(x) for x in teile[1:13]]
            w, h = int(teile[13]), int(teile[14])
        except (ValueError, IndexError):
            continue
        if w <= 0 or h <= 0:
            continue
        s = (breite / w) if breite else 1.0
        linsen = []
        for i in (0, 6):
            linsen.append({"radius": z[i] * s, "cx": z[i + 1] * s, "cy": z[i + 2] * s,
                           "werk_drehung": [z[i + 3], z[i + 4], z[i + 5]]})
        return {"linsen": linsen, "breite": w, "hoehe": h, "roh": m.group().decode()}
    return None


def _dunkel(a: np.ndarray) -> float:
    return float(a.mean()) if a.size else 255.0


def format_erkennen(pfad=None, bild: np.ndarray | None = None) -> dict:
    """{format, breite, hoehe, container, kalibrierung?}. ``format``: equirect | doppel_fischauge | unbekannt."""
    container = "bild"
    if pfad is not None:
        p = Path(pfad)
        if not p.is_file():
            raise FileNotFoundError(f"Datei nicht gefunden: {p}")
        if p.suffix.lower() == ".insp":
            if not _ist_jpeg(p):
                raise ValueError(f"{p.name}: .insp ist kein JPEG – dieses Format kenne ich nicht.")
            container = "insp (JPEG)"
        elif _ist_jpeg(p):
            container = "jpeg"
        if bild is None:
            bild = lesen(p)
    if bild is None:
        raise ValueError("pfad oder bild angeben")
    h, w = bild.shape[:2]
    out = {"format": "unbekannt", "breite": int(w), "hoehe": int(h), "container": container}
    if abs(w / h - 2.0) > 0.02:
        out["hinweis"] = "Seitenverhältnis ist nicht 2:1 – weder Equirect noch Doppel-Fischauge nebeneinander."
        return out
    grau = bild.mean(axis=2) if bild.ndim == 3 else bild.astype(np.float32)
    k = max(4, h // 40)
    ecken = []
    for x0 in (0, w // 2):
        for y in (0, h - k):
            for x in (x0, x0 + w // 2 - k):
                ecken.append(_dunkel(grau[y:y + k, x:x + k]))
    mitte_oben = _dunkel(grau[0:k, w // 2 - k // 2:w // 2 + k // 2])
    mitte_unten = _dunkel(grau[h - k:h, w // 2 - k // 2:w // 2 + k // 2])
    innen = _dunkel(grau[h // 2 - k:h // 2 + k, w // 4 - k:w // 4 + k])
    if max(ecken) < 20 and mitte_oben < 30 and mitte_unten < 30 and innen > max(ecken) + 10:
        out["format"] = "doppel_fischauge"
    else:
        out["format"] = "equirect"
    if pfad is not None and out["format"] == "doppel_fischauge":
        kal = insp_kalibrierung(pfad, breite=w)
        if kal:
            out["kalibrierung"] = kal
    return out


# ---------------------------------------------------------------- Kreise schätzen

def _kreis_anpassen(xs: np.ndarray, ys: np.ndarray) -> tuple[float, float, float]:
    """Kreis durch Randpunkte (algebraische Anpassung nach Kåsa)."""
    a = np.column_stack([xs, ys, np.ones_like(xs)])
    b = xs ** 2 + ys ** 2
    c, *_ = np.linalg.lstsq(a, b, rcond=None)
    cx, cy = c[0] / 2, c[1] / 2
    return float(cx), float(cy), float(math.sqrt(max(c[2] + cx ** 2 + cy ** 2, 1.0)))


def kreise_schaetzen(bild: np.ndarray, schwelle: float = 18.0) -> list[dict]:
    """Mitte und Radius der beiden Bildkreise aus den hellen Bereichen (je Bildhälfte).

    Randpunkte = erster/letzter helle Pixel je Zeile (nur der mittlere Teil, oben/unten kann abgeschnitten sein);
    Ausreißer (z. B. dunkle Bildinhalte am Rand) werden in zwei Runden verworfen."""
    h, w = bild.shape[:2]
    schritt = max(1, h // 480)
    grau = bild[::schritt, ::schritt].astype(np.float32).max(axis=2)
    hh, ww = grau.shape
    out = []
    for i in range(2):
        teil = grau[:, i * ww // 2:(i + 1) * ww // 2] > schwelle
        xs, ys = [], []
        for y in range(int(hh * 0.15), int(hh * 0.85)):
            reihe = np.flatnonzero(teil[y])
            if reihe.size < 4:
                continue
            for x in (reihe[0], reihe[-1]):
                xs.append(x + i * ww // 2)
                ys.append(y)
        if len(xs) < 20:
            raise ValueError("Bildkreise nicht gefunden – ist das ein Doppel-Fischauge?")
        xs_a, ys_a = np.asarray(xs, float), np.asarray(ys, float)
        maske = np.ones(xs_a.size, bool)
        for _ in range(3):
            cx, cy, r = _kreis_anpassen(xs_a[maske], ys_a[maske])
            abw = np.abs(np.hypot(xs_a - cx, ys_a - cy) - r)
            maske = abw < max(2.0, 3 * float(np.median(abw[maske])) + 1)
        cx, cy, r = _kreis_anpassen(xs_a[maske], ys_a[maske])
        out.append({"cx": (cx + 0.5) * schritt - 0.5, "cy": (cy + 0.5) * schritt - 0.5, "radius": r * schritt})
    return out


# ---------------------------------------------------------------- Geometrie

def _drehung(yaw: float, pitch: float, roll: float) -> np.ndarray:
    """Matrix M: Kameraachsen → Welt. Erst roll (um z), dann pitch (um x, + = hoch), dann yaw (um y, + = rechts)."""
    y, p, r = (math.radians(v) for v in (yaw, pitch, roll))
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    rx = np.array([[1, 0, 0], [0, math.cos(p), math.sin(p)], [0, -math.sin(p), math.cos(p)]])
    rz = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    return ry @ rx @ rz


def _richtungen_equirect(breite: int, hoehe: int, zeile0: int, zeile1: int) -> np.ndarray:
    lon = ((np.arange(breite, dtype=np.float32) + 0.5) / breite * 2 - 1) * np.float32(math.pi)
    lat = (0.5 - (np.arange(zeile0, zeile1, dtype=np.float32) + 0.5) / hoehe) * np.float32(math.pi)
    lon, lat = np.meshgrid(lon, lat)
    cl = np.cos(lat)
    return np.stack([cl * np.sin(lon), np.sin(lat), cl * np.cos(lon)], axis=-1).reshape(-1, 3)


def _richtungen_ansicht(yaw, pitch, fov, breite, hoehe, roll=0.0, versatz=0.0) -> np.ndarray:
    """Lochkamera-Strahlen. ``versatz`` (Grad) schiebt den Bildausschnitt nach oben, ohne die Kamera zu kippen
    (wie ein Shift-Objektiv): Senkrechte bleiben bei pitch 0 parallel – gut für frontale Fassaden."""
    f = (breite / 2) / math.tan(math.radians(fov) / 2)
    xs = (np.arange(breite, dtype=np.float32) + 0.5 - breite / 2) / f
    ys = -(np.arange(hoehe, dtype=np.float32) + 0.5 - hoehe / 2) / f + np.float32(math.tan(math.radians(versatz)))
    xs, ys = np.meshgrid(xs, ys)
    c = np.stack([xs, ys, np.ones_like(xs)], axis=-1).reshape(-1, 3)
    c /= np.linalg.norm(c, axis=1, keepdims=True)
    return c @ _drehung(yaw, pitch, roll).T.astype(np.float32)


def _bilinear(bild: np.ndarray, x: np.ndarray, y: np.ndarray, rund_x: bool = False) -> np.ndarray:
    h, w = bild.shape[:2]
    x0 = np.floor(x)
    y0 = np.floor(y)
    fx = (x - x0)[:, None].astype(np.float32)
    fy = (y - y0)[:, None].astype(np.float32)
    x0 = x0.astype(np.int64)
    y0 = y0.astype(np.int64)
    if rund_x:
        xa, xb = x0 % w, (x0 + 1) % w
    else:
        xa, xb = np.clip(x0, 0, w - 1), np.clip(x0 + 1, 0, w - 1)
    ya, yb = np.clip(y0, 0, h - 1), np.clip(y0 + 1, 0, h - 1)
    b = bild if bild.ndim == 3 else bild[:, :, None]
    oben = b[ya, xa].astype(np.float32) * (1 - fx) + b[ya, xb].astype(np.float32) * fx
    unten = b[yb, xa].astype(np.float32) * (1 - fx) + b[yb, xb].astype(np.float32) * fx
    return oben * (1 - fy) + unten * fy


def _glatt(t: np.ndarray) -> np.ndarray:
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------- Stitch-Parameter

def _zusammenfuehren(basis: dict, neu: dict | None) -> dict:
    out = deepcopy(basis)
    for k, v in (neu or {}).items():
        if k == "linsen" and isinstance(v, list):
            for i, lv in enumerate(v[:2]):
                if isinstance(lv, dict) and i < len(out.get("linsen", [])):
                    out["linsen"][i].update(lv)
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


def parameter_schaetzen(bild: np.ndarray, kalibrierung: dict | None = None, fov: float | None = None) -> dict:
    """Startwerte: Werkskalibrierung (falls vorhanden), sonst Kreise aus dem Bild geschätzt."""
    p = deepcopy(_STANDARD)
    if fov:
        p["fov"] = float(fov)
    if kalibrierung and len(kalibrierung.get("linsen", [])) == 2:
        kreise = [{k: float(l[k]) for k in ("cx", "cy", "radius")} for l in kalibrierung["linsen"]]
        p["herkunft"] = "werkskalibrierung"
    else:
        kreise = kreise_schaetzen(bild)
        p["herkunft"] = "aus_bild_geschaetzt"
    p["linsen"] = [{**k, "yaw": 0.0, "pitch": 0.0, "roll": 0.0, "verstaerkung": [1.0, 1.0, 1.0]} for k in kreise]
    return p


class _Fischauge:
    """Tastet ein Doppel-Fischauge für Weltrichtungen ab (Mischung beider Linsen mit weicher Naht)."""

    def __init__(self, bild: np.ndarray, p: dict):
        self.bild, self.p = bild, p
        hz = p.get("horizont") or {}
        welt = _drehung(0.0, float(hz.get("pitch", 0)), float(hz.get("roll", 0)))
        self.halb = math.radians(float(p["fov"]) / 2)
        self.linsen = []
        for i, l in enumerate(p["linsen"]):
            basis = np.eye(3) if i == 0 else np.diag([-1.0, 1.0, -1.0])
            m = _drehung(float(l.get("yaw", 0)), float(l.get("pitch", 0)), float(l.get("roll", 0)))
            # Weltrichtung → Linsenachsen: (M_l)^T · B · H^T
            t = (m.T @ basis @ welt.T).astype(np.float32)
            self.linsen.append((t, float(l["cx"]), float(l["cy"]), float(l["radius"]) / self.halb,
                                np.asarray(l.get("verstaerkung", [1, 1, 1]), np.float32)))

    def linse(self, i: int, dirs: np.ndarray, farbe: bool = True):
        """(werte, theta, gueltig) einer Linse."""
        t, cx, cy, f, g = self.linsen[i]
        v = dirs @ t.T
        theta = np.arccos(np.clip(v[:, 2], -1, 1))
        rxy = np.maximum(np.hypot(v[:, 0], v[:, 1]), 1e-9)
        r = f * theta / rxy
        x, y = cx + r * v[:, 0], cy - r * v[:, 1]
        gueltig = theta <= self.halb
        quelle = self.bild if farbe else self.grau
        werte = _bilinear(quelle, x, y)
        if farbe:
            werte = werte * g
        return werte, theta, gueltig

    def abtasten(self, dirs: np.ndarray) -> np.ndarray:
        naht = math.radians(max(0.1, float(self.p.get("naht", 4.0))))
        werte, gew = [], []
        for i in range(2):
            w, theta, ok = self.linse(i, dirs)
            g = _glatt((math.pi / 2 + naht / 2 - theta) / naht) * ok
            werte.append(w)
            gew.append(g.astype(np.float32))
        summe = gew[0] + gew[1]
        a = np.where(summe > 0, gew[0] / np.maximum(summe, 1e-9), 0.0)[:, None]
        b = np.where(summe > 0, gew[1] / np.maximum(summe, 1e-9), 0.0)[:, None]
        return werte[0] * a + werte[1] * b


class _Equirect:
    def __init__(self, bild: np.ndarray):
        self.bild = bild

    def abtasten(self, dirs: np.ndarray) -> np.ndarray:
        h, w = self.bild.shape[:2]
        lon = np.arctan2(dirs[:, 0], dirs[:, 2])
        lat = np.arcsin(np.clip(dirs[:, 1], -1, 1))
        x = (lon / (2 * math.pi) + 0.5) * w - 0.5
        y = (0.5 - lat / math.pi) * h - 0.5
        return _bilinear(self.bild, x, y, rund_x=True)


def _ring(delta_grad: float, schritte_t: int = 9, schritte_a: int = 1440) -> np.ndarray:
    """Weltrichtungen im Überlappungsband um die Naht (z = 0), ohne den unteren Bereich (Hand/Stativ)."""
    a = np.linspace(0, 2 * math.pi, schritte_a, endpoint=False, dtype=np.float32)
    a = a[np.sin(a) > -0.45]
    t = np.radians(np.linspace(-delta_grad, delta_grad, schritte_t, dtype=np.float32))
    a, t = np.meshgrid(a, t)
    return np.stack([np.cos(a) * np.cos(t), np.sin(a) * np.cos(t), np.sin(t)], axis=-1).reshape(-1, 3)


def _verkleinert(bild: np.ndarray, faktor: int) -> np.ndarray:
    if faktor <= 1:
        return bild
    from PIL import Image
    im = Image.fromarray(bild)
    return np.asarray(im.reduce(faktor))


def _skaliert(p: dict, faktor: float) -> dict:
    q = deepcopy(p)
    for l in q["linsen"]:
        for k in ("cx", "cy"):
            l[k] = (l[k] + 0.5) / faktor - 0.5
        l["radius"] = l["radius"] / faktor
    return q


def naht_fehler(bild: np.ndarray, p: dict, delta_grad: float = 4.0) -> float:
    """Mittlerer Helligkeitsunterschied beider Linsen im Überlappungsband (0–255, getrimmt). Kleiner = besser."""
    fa = _Fischauge(bild, p)
    fa.grau = bild.astype(np.float32).mean(axis=2) if bild.ndim == 3 else bild
    dirs = _ring(delta_grad)
    wa, _, oka = fa.linse(0, dirs, farbe=False)
    wb, _, okb = fa.linse(1, dirs, farbe=False)
    ok = oka & okb
    if ok.sum() < 100:
        return 255.0
    a, b = wa[ok, 0], wb[ok, 0]
    a = a * (b.mean() / max(a.mean(), 1e-6))
    diff = np.sort(np.abs(a - b))
    return float(diff[: int(diff.size * 0.8)].mean())


def naht_optimieren(bild: np.ndarray, p: dict, felder=("fov", "yaw", "pitch", "roll"),
                    faktor: int = 4) -> dict:
    """Passt Sichtfeld und Drehung der hinteren Linse so an, dass die Überlappung möglichst gleich aussieht.

    Koordinatenabstieg mit Schrittweiten-Halbierung auf einem verkleinerten Bild, danach Feinschliff auf halber
    Größe. Ergebnis: neue Parameter mit ``optimiert`` = {fehler_vorher, fehler_nachher}."""
    p = deepcopy(p)
    start = {"fov": 4.0, "yaw": 1.0, "pitch": 1.0, "roll": 1.0}
    ende = {"fov": 0.05, "yaw": 0.02, "pitch": 0.02, "roll": 0.02}
    vorher = None
    for fk in (faktor, max(1, faktor // 2)):
        klein = _verkleinert(bild, fk)
        delta = max(1.0, min(5.0, float(p["fov"]) / 2 - 90 - 1.0))

        def kosten(q):
            return naht_fehler(klein, _skaliert(q, fk), delta)

        best = kosten(p)
        if vorher is None:
            vorher = best
        schritt = {k: (start[k] if fk == faktor else start[k] / 4) for k in felder}
        for _ in range(200):
            besser = False
            for k in felder:
                for vz in (1, -1):
                    q = deepcopy(p)
                    if k == "fov":
                        q["fov"] = float(np.clip(q["fov"] + vz * schritt[k], 182.0, 230.0))
                    else:
                        q["linsen"][1][k] = q["linsen"][1].get(k, 0.0) + vz * schritt[k]
                    c = kosten(q)
                    if c < best - 1e-4:
                        p, best, besser = q, c, True
                        break
            if not besser:
                schritt = {k: v / 2 for k, v in schritt.items()}
                if all(schritt[k] < ende[k] for k in felder):
                    break
    p["optimiert"] = {"fehler_vorher": round(vorher, 3), "fehler_nachher": round(best, 3)}
    for k in ("fov",):
        p[k] = round(float(p[k]), 3)
    for k in ("yaw", "pitch", "roll"):
        p["linsen"][1][k] = round(float(p["linsen"][1].get(k, 0.0)), 3)
    return p


def helligkeit_angleichen(bild: np.ndarray, p: dict) -> dict:
    """Je Linse und Farbkanal ein Faktor, sodass beide im Überlappungsband gleich hell sind."""
    p = deepcopy(p)
    for l in p["linsen"]:
        l["verstaerkung"] = [1.0, 1.0, 1.0]
    klein = _verkleinert(bild, 4)
    fa = _Fischauge(klein, _skaliert(p, 4))
    dirs = _ring(max(1.0, min(5.0, float(p["fov"]) / 2 - 91)))
    wa, _, oka = fa.linse(0, dirs)
    wb, _, okb = fa.linse(1, dirs)
    ok = oka & okb
    if ok.sum() < 100:
        return p
    ma, mb = wa[ok].mean(axis=0), wb[ok].mean(axis=0)
    ziel = np.sqrt(ma * mb)
    p["linsen"][0]["verstaerkung"] = [round(float(x), 4) for x in ziel / np.maximum(ma, 1e-6)]
    p["linsen"][1]["verstaerkung"] = [round(float(x), 4) for x in ziel / np.maximum(mb, 1e-6)]
    return p


# ---------------------------------------------------------------- Aufnahme (mit Zwischenspeicher)

def _senkrechte_wertung(quelle, ansichten) -> float:
    """Wie scharf sich waagerechte Helligkeitssprünge spaltenweise aufsummieren (Radon-Gedanke): stehen
    Hauskanten, Masten und Stämme genau senkrecht, addieren sie sich in einer Spalte, sonst verschmieren sie."""
    s, n = 0.0, 0.0
    for dirs, (h, w) in ansichten:
        g = quelle.abtasten(dirs).mean(axis=1).reshape(h, w)
        gx = g[:, 1:] - g[:, :-1]
        s += float((gx.sum(axis=0) ** 2).sum())
        n += float((gx ** 2).sum()) * h
    return s / n if n > 0 else 0.0


def horizont_schaetzen(bild: np.ndarray, p: dict, grenze: float = 20.0) -> dict:
    """Schätzt die Kameraneigung (pitch/roll), sodass senkrechte Kanten rundherum senkrecht stehen.

    Grobes Raster (±``grenze``, 4°) auf Viertelgröße, dann Feinsuche bis 0,25° auf halber Größe.
    Ergebnis in ``horizont`` = {pitch, roll, wertung_vorher, wertung_nachher}; bei kaum Verbesserung 0/0."""
    p = deepcopy(p)

    def bewerter(faktor, breite, hoehe):
        klein = _verkleinert(bild, faktor)
        pk = _skaliert(p, faktor)
        ansichten = [(_richtungen_ansicht(yaw, 15.0, 70.0, breite, hoehe), (hoehe, breite)) for yaw in range(0, 360, 30)]

        def wert(ph, rl):
            q = deepcopy(pk)
            q["horizont"] = {"pitch": ph, "roll": rl}
            return _senkrechte_wertung(_Fischauge(klein, q), ansichten)
        return wert

    grob = bewerter(4, 160, 128)
    raster = np.arange(-grenze, grenze + 0.01, 4.0)
    _, ph, rl = max((grob(float(a), float(b)), float(a), float(b)) for a in raster for b in raster)
    fein = bewerter(2, 256, 200)
    vorher = fein(0.0, 0.0)
    best = fein(ph, rl)
    for st in (2.0, 1.0, 0.5, 0.25):
        kand = [(fein(ph + dp, rl + dr), ph + dp, rl + dr) for dp in (-st, 0.0, st) for dr in (-st, 0.0, st)
                if (dp or dr) and abs(ph + dp) <= grenze and abs(rl + dr) <= grenze]
        c = max(kand)
        if c[0] > best:
            best, ph, rl = c
    if best < vorher * 1.03:
        ph, rl, best = 0.0, 0.0, vorher
    p["horizont"] = {"pitch": round(ph, 2), "roll": round(rl, 2),
                     "wertung_vorher": round(vorher, 5), "wertung_nachher": round(best, 5)}
    return p


def _cache_dir(sha: str) -> Path:
    return pfade.werkstatt() / "cache" / "rundum" / sha[:16]


class Aufnahme:
    """Eine Rundum-Aufnahme: Bild, Format, Stitch-Parameter (gespeichert im Werkstatt-Zwischenspeicher).

    ``parameter`` überschreibt geschätzte Werte (z. B. {"fov": 196, "horizont": {"pitch": -5, "roll": 2}});
    ein vorgegebener Horizont wird nicht geschätzt. ``neu`` verwirft gespeicherte Werte."""

    def __init__(self, pfad, parameter: dict | None = None, optimieren: bool = True, neu: bool = False):
        self.pfad = Path(pfad).expanduser()
        if not self.pfad.is_file():
            raise FileNotFoundError(f"Datei nicht gefunden: {self.pfad}")
        self.sha = d.sha256_datei(self.pfad)
        self.bild = lesen(self.pfad)
        self.info = format_erkennen(self.pfad, self.bild)
        self.format = self.info["format"]
        if self.format == "unbekannt":
            raise ValueError(f"{self.pfad.name}: kein 360°-Format erkannt. {self.info.get('hinweis', '')}".strip())
        self.cache = _cache_dir(self.sha)
        self.parameter = None
        if self.format == "doppel_fischauge":
            gespeichert = self.cache / "stitch.json"
            p = d.json_lesen(gespeichert) if gespeichert.is_file() and not neu else None
            if p is None:
                p = parameter_schaetzen(self.bild, self.info.get("kalibrierung"))
                if optimieren:
                    p = naht_optimieren(self.bild, p)
                p = helligkeit_angleichen(self.bild, p)
                d.json_schreiben(gespeichert, p)
            # Horizont nur schätzen, wenn er nicht vorgegeben ist (und nur einmal je Aufnahme)
            if optimieren and "horizont" not in (parameter or {}) and "wertung_nachher" not in p.get("horizont", {}):
                p = horizont_schaetzen(self.bild, p)
                d.json_schreiben(gespeichert, p)
            if parameter:
                p = _zusammenfuehren(p, parameter)
                p["herkunft"] = str(p.get("herkunft", "")) + "+überschrieben"
            self.parameter = p
            self.quelle = _Fischauge(self.bild, p)
        else:
            self.quelle = _Equirect(self.bild)

    def equirect(self, breite: int | None = None) -> np.ndarray:
        if self.format == "equirect" and (breite is None or breite == self.bild.shape[1]):
            return self.bild
        breite = int(breite or self.bild.shape[1])
        breite -= breite % 2
        hoehe = breite // 2
        out = np.empty((hoehe, breite, 3), np.uint8)
        for z0 in range(0, hoehe, _ZEILEN_JE_BLOCK):
            z1 = min(hoehe, z0 + _ZEILEN_JE_BLOCK)
            werte = self.quelle.abtasten(_richtungen_equirect(breite, hoehe, z0, z1))
            out[z0:z1] = np.clip(werte + 0.5, 0, 255).astype(np.uint8).reshape(z1 - z0, breite, 3)
        return out

    def ansicht(self, yaw: float = 0.0, pitch: float = 0.0, fov: float = 90.0, breite: int = 1024,
                hoehe: int | None = None, roll: float = 0.0, versatz: float = 0.0) -> np.ndarray:
        """Perspektivisches Einzelbild (Lochkamera), direkt aus der Quelle abgetastet (nur ein Umrechnungsschritt)."""
        hoehe = int(hoehe or breite)
        if not (1 <= fov < 179):
            raise ValueError("fov muss zwischen 1 und 179 Grad liegen")
        if breite < 16 or hoehe < 16 or breite * hoehe > 16_000_000:
            raise ValueError("Ansichtsgröße unpassend (16 px bis 16 Megapixel)")
        out = np.empty((hoehe, breite, 3), np.uint8)
        if not (-60 <= versatz <= 60):
            raise ValueError("versatz muss zwischen -60 und 60 Grad liegen")
        dirs = _richtungen_ansicht(yaw, pitch, fov, breite, hoehe, roll, versatz)
        for z0 in range(0, hoehe, _ZEILEN_JE_BLOCK):
            z1 = min(hoehe, z0 + _ZEILEN_JE_BLOCK)
            werte = self.quelle.abtasten(dirs[z0 * breite:z1 * breite])
            out[z0:z1] = np.clip(werte + 0.5, 0, 255).astype(np.uint8).reshape(z1 - z0, breite, 3)
        return out

    def beschreibung(self) -> dict:
        out = {"datei": self.pfad.name, "sha256": self.sha, **{k: v for k, v in self.info.items() if k != "kalibrierung"}}
        if self.info.get("kalibrierung"):
            out["werkskalibrierung"] = True
        if self.parameter:
            out["stitch"] = self.parameter
        return out


# ---------------------------------------------------------------- Vorschläge

def vorschlag_rundherum(anzahl: int = 8, fov: float = 90.0, pitch: float = 0.0, breite: int = 1024,
                        hoehe: int | None = None) -> list[dict]:
    """Gleichmäßig verteilte Ansichten rundherum (Standard 8 × 45°)."""
    anzahl = max(1, int(anzahl))
    return [{"name": f"rundherum_{i + 1:02d}", "yaw": round(i * 360.0 / anzahl - (360.0 if i * 360.0 / anzahl > 180 else 0), 3),
             "pitch": float(pitch), "fov": float(fov), "breite": int(breite), "hoehe": int(hoehe or breite)}
            for i in range(anzahl)]


def vorschlag_fassade(aufnahme: Aufnahme, anzahl: int = 3, fov: float = 70.0, versatz: float = 8.0,
                      breite: int = 1024, hoehe: int | None = None) -> list[dict]:
    """Kandidaten für eine frontale Fassadenansicht: Richtungen mit vielen *langen geraden* Kanten knapp über
    dem Horizont (Hauskanten, Traufen, Fensterreihen, Fachwerk). Kurze Kanten mit wechselndem Vorzeichen (Laub,
    Äste) heben sich in den Summen auf. Kamera waagerecht (pitch 0), Ausschnitt um ``versatz`` Grad nach oben
    geschoben: Hauskanten bleiben senkrecht. Bester zuerst; ``wertung`` 0–1 (relativ zum besten)."""
    eq = aufnahme.equirect(1024).astype(np.float32).mean(axis=2)
    h, w = eq.shape
    lat = (0.5 - (np.arange(h) + 0.5) / h) * 180
    gx = np.diff(eq, axis=1, append=eq[:, :1])
    gy = np.diff(eq, axis=0, append=eq[-1:, :])
    spalte = np.zeros(w, np.float32)
    for lo in range(-5, 35, 8):                      # senkrechte Kanten: Summe über je 8° Höhe
        zeilen = (lat >= lo) & (lat < lo + 8)
        spalte += np.abs(gx[zeilen].sum(axis=0))
    zeilen = (lat >= -5) & (lat < 35)                # waagerechte Kanten: Mittel über ~5° Breite
    k = 15
    gyz = gy[zeilen]
    rund = np.concatenate([gyz[:, -k:], gyz, gyz[:, :k]], axis=1).cumsum(axis=1)
    mittel = (rund[:, 2 * k:2 * k + w] - rund[:, k - 1:k - 1 + w]) / (k + 1)
    spalte += 0.5 * np.abs(mittel).sum(axis=0)       # halb gewichtet: Mauern, Zäune, Bordsteine
    fenster = max(3, int(w * fov / 360 * 0.8))
    rund = np.concatenate([spalte, spalte[:fenster]])
    summe = np.convolve(rund, np.ones(fenster, np.float32), mode="valid")[:w]
    mitte = (np.arange(w) + fenster / 2) % w
    werte = summe / max(float(summe.max()), 1e-6)
    out, belegt = [], []
    for idx in np.argsort(-werte):
        yaw = float((mitte[idx] + 0.5) / w * 360 - 180)
        if any(abs((yaw - b + 180) % 360 - 180) < fov * 0.6 for b in belegt):
            continue
        belegt.append(yaw)
        out.append({"name": f"fassade_{len(out) + 1}", "yaw": round(yaw, 1), "pitch": 0.0, "versatz": float(versatz),
                    "fov": float(fov),
                    "breite": int(breite), "hoehe": int(hoehe or breite), "wertung": round(float(werte[idx]), 3)})
        if len(out) >= anzahl:
            break
    return out


# ---------------------------------------------------------------- Dateien

def speichern(bild: np.ndarray, ziel, qualitaet: int = 92) -> Path:
    from PIL import Image
    ziel = Path(ziel)
    buf = io.BytesIO()
    fmt = "PNG" if ziel.suffix.lower() == ".png" else "JPEG"
    kw = {} if fmt == "PNG" else {"quality": qualitaet, "subsampling": 0}
    Image.fromarray(bild).save(buf, fmt, **kw)
    return d.schreiben(ziel, buf.getvalue())


def _ansicht_name(stem: str, a: dict) -> str:
    def z(v):
        return f"{'m' if v < 0 else 'p'}{abs(v):05.1f}".replace(".", "_")
    name = f"{stem}_y{z(float(a['yaw']))}_p{z(float(a['pitch']))}_f{int(round(float(a['fov']))):03d}"
    return name + (f"_v{z(float(a['versatz']))}" if a.get("versatz") else "")


def kontaktbogen(bilder: list[tuple[str, np.ndarray]], spalten: int = 4, kante: int = 256) -> np.ndarray:
    """Kleine Übersicht mehrerer Ansichten mit Beschriftung."""
    from PIL import Image, ImageDraw
    zeilen = max(1, math.ceil(len(bilder) / spalten))
    bogen = Image.new("RGB", (spalten * kante, zeilen * (kante + 18)), (30, 30, 30))
    zeichner = ImageDraw.Draw(bogen)
    for i, (text, b) in enumerate(bilder):
        im = Image.fromarray(b)
        im.thumbnail((kante, kante))
        x, y = (i % spalten) * kante, (i // spalten) * (kante + 18)
        bogen.paste(im, (x, y + 18))
        zeichner.text((x + 4, y + 3), text, fill=(230, 230, 230))
    return np.asarray(bogen)


def ansehen(pfad, parameter: dict | None = None, optimieren: bool = True, neu: bool = False,
            vorschau_breite: int = 2048) -> dict:
    """Format, Stitch-Parameter, Equirect-Vorschau und Kontaktbogen der 8 Rundum-Ansichten (im Zwischenspeicher)."""
    a = Aufnahme(pfad, parameter, optimieren, neu)
    eq = a.equirect(vorschau_breite)
    p_eq = speichern(eq, a.cache / f"equirect_{vorschau_breite}.jpg")
    bilder = [(f"yaw {v['yaw']:+.0f}°", a.ansicht(v["yaw"], v["pitch"], v["fov"], 384)) for v in vorschlag_rundherum()]
    p_kb = speichern(kontaktbogen(bilder), a.cache / "rundherum_8.jpg")
    out = a.beschreibung()
    out.update(equirect_vorschau=str(p_eq), kontaktbogen=str(p_kb),
               fassade_vorschlaege=vorschlag_fassade(a))
    return out


def ansichten_ausschneiden(pfad, ansichten: list[dict] | None = None, vorschlag: str | None = None,
                           parameter: dict | None = None, ziel_dir=None) -> list[dict]:
    """Ansichten als JPEG schreiben. ``ansichten``: [{yaw, pitch, fov, breite, hoehe, roll?, versatz?, name?}] oder
    ``vorschlag`` = "rundherum" | "fassade". Ziel: Zwischenspeicher der Aufnahme (Standard) oder ``ziel_dir``."""
    a = Aufnahme(pfad, parameter)
    liste = list(ansichten or [])
    if vorschlag == "rundherum":
        liste += vorschlag_rundherum()
    elif vorschlag == "fassade":
        liste += vorschlag_fassade(a)
    elif vorschlag:
        raise ValueError(f"Unbekannter Vorschlag: {vorschlag} (erlaubt: rundherum, fassade)")
    if not liste:
        raise ValueError("Keine Ansicht angegeben (ansichten oder vorschlag)")
    ziel = Path(ziel_dir) if ziel_dir else a.cache / "ansichten"
    out = []
    for v in liste:
        v = _ansicht_normal(v)
        bild = a.ansicht(v["yaw"], v["pitch"], v["fov"], v["breite"], v["hoehe"], v["roll"], v["versatz"])
        datei = speichern(bild, ziel / f"{_ansicht_name(a.pfad.stem, v)}.jpg")
        out.append({**v, "pfad": str(datei)})
    return out


def _ansicht_normal(v: dict) -> dict:
    b = int(v.get("breite", 1024))
    return {"name": v.get("name", ""), "yaw": float(v.get("yaw", 0.0)), "pitch": float(v.get("pitch", 0.0)),
            "fov": float(v.get("fov", 90.0)), "breite": b, "hoehe": int(v.get("hoehe") or b),
            "roll": float(v.get("roll", 0.0)), "versatz": float(v.get("versatz", 0.0)), **({"wertung": v["wertung"]} if "wertung" in v else {})}


def als_quelle(projekt: str, bereich: str, modell: str, pfad, ansicht: dict | None = None,
               vorschlag: str | None = None, parameter: dict | None = None, als_eingabe: bool = True,
               equirect_mitnehmen: bool = True, notiz: str = "") -> dict:
    """Eine Ansicht ausschneiden und als Quelle (``ki_eingabe``) ins Modell übernehmen.

    Herkunft, Ausschnitt-Parameter und Stitch-Parameter stehen im Eintrag unter ``rundum``; Lizenz „eigen“
    (eigene Aufnahme). Optional wird das Equirect einmalig als ``referenz`` mit abgelegt."""
    from core.dienste import import_dateien, projekte
    md = projekte.modell_pfad(projekt, bereich, modell)
    a = Aufnahme(pfad, parameter)
    if ansicht is None:
        if vorschlag in (None, "fassade"):
            ansicht = vorschlag_fassade(a, anzahl=1)[0]
        elif vorschlag == "rundherum":
            ansicht = vorschlag_rundherum()[0]
        else:
            raise ValueError(f"Unbekannter Vorschlag: {vorschlag}")
    v = _ansicht_normal(ansicht)
    herkunft_info = {"aufnahme": a.pfad.name, "aufnahme_sha256": a.sha, "format": a.format,
                     "ausschnitt": {k: v[k] for k in ("yaw", "pitch", "fov", "breite", "hoehe", "roll", "versatz")}}
    if a.parameter:
        herkunft_info["stitch"] = {k: a.parameter[k] for k in ("modell", "fov", "naht", "horizont", "linsen", "herkunft")
                                   if k in a.parameter}
    qj = md / "quellen" / "quellen.json"
    eintraege = []
    if equirect_mitnehmen:
        bekannt = any((q.get("rundum") or {}).get("aufnahme_sha256") == a.sha and q.get("art") == "referenz"
                      for q in d.json_lesen(qj, []))
        if not bekannt:
            tmp = speichern(a.equirect(), a.cache / "export" / f"{a.pfad.stem}_equirect.jpg", 90)
            e = import_dateien.importieren(projekt, bereich, modell, tmp, "referenz", herkunft=HERKUNFT, lizenz="eigen")
            eintraege.append((e["datei"], {k: herkunft_info[k] for k in herkunft_info if k != "ausschnitt"}, "360°-Panorama (Equirect)"))
    bild = a.ansicht(v["yaw"], v["pitch"], v["fov"], v["breite"], v["hoehe"], v["roll"], v["versatz"])
    tmp = speichern(bild, a.cache / "export" / f"{_ansicht_name(a.pfad.stem, v)}.jpg")
    e = import_dateien.importieren(projekt, bereich, modell, tmp, "ki_eingabe", herkunft=HERKUNFT, lizenz="eigen")
    eintraege.append((e["datei"], herkunft_info, notiz or f"Ausschnitt aus 360°-Aufnahme {a.pfad.name}"))
    daten = d.json_lesen(qj, [])
    for datei, info, text in eintraege:
        for q in daten:
            if q["datei"] == datei:
                q["rundum"] = info
                q["notiz"] = text
                q["original"] = a.pfad.name
    d.json_schreiben(qj, daten)
    if als_eingabe:
        projekte.modell_speichern(projekt, bereich, modell, {"eingabe": e["datei"]})
    ergebnis = next(q for q in daten if q["datei"] == e["datei"])
    return {**ergebnis, "pfad": str(md / "quellen" / e["datei"]), "als_eingabe": bool(als_eingabe)}



def vorschau_jpeg(pfad, max_kante: int = 1024, qualitaet: int = 85) -> bytes:
    """Kleines JPEG (längste Kante ``max_kante``) für Antworten an die KI."""
    from PIL import Image
    with Image.open(pfad) as im:
        im = im.convert("RGB")
        im.thumbnail((max_kante, max_kante))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=qualitaet)
        return buf.getvalue()
