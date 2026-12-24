"""Bildcheck vor dem Kneten: Ist das Bild ein einzelnes Objekt – oder eine Übersicht/Collage?

TRELLIS.2 macht aus *einem* Objekt ein Modell. Übersichtsbilder (mehrere Ansichten nebeneinander, Bildraster,
Beschriftungsleiste) ergeben unbrauchbare Klumpen. Dieser Check ist bewusst einfach (keine KI, keine Texterkennung)
und warnt nur – er blockiert nie.

Geprüft wird:
* sehr breites bzw. sehr hohes Seitenverhältnis (über 2,2 : 1),
* mehrere Bildfelder (gerade, durchgehende Trennkanten wie bei einer Collage),
* mehrere getrennte Objekte (über die Freistellung/Transparenz oder bei einfarbigem Hintergrund),
* eine Beschriftungsleiste oben oder unten (heller/dunkler Balken mit Schrift),
* Dateinamen wie „uebersicht“, „collage“, „sheet“, „clips“.
"""
from __future__ import annotations

import re
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

GRENZE_VERHAELTNIS = 2.2
NAMEN = ("uebersicht", "ubersicht", "übersicht", "collage", "sheet", "clips", "overview", "kontaktbogen", "contact")
HAUPTTEXT = ("Dieses Bild sieht nach einer Übersicht mit mehreren Ansichten aus. TRELLIS braucht ein einzelnes Objekt. "
             "Schneide eins aus (✂ Zuschneiden) oder lass die KI bauen.")
_cache: dict[tuple, dict] = {}


def _laden(pfad: Path) -> Image.Image:
    im = Image.open(pfad)
    try:
        im.draft("RGB", (800, 800))                        # JPEG: gleich verkleinert lesen (schnell)
    except (AttributeError, ValueError):
        pass
    im.load()
    return im


def _klein(im: Image.Image, seite: int) -> Image.Image:
    k = im.copy()
    k.thumbnail((seite, seite), Image.BILINEAR)
    return k


def _hat_alpha(im: Image.Image) -> np.ndarray | None:
    """Alpha-Maske (True = Vordergrund), wenn das Bild echt freigestellt ist – sonst None."""
    if im.mode not in ("RGBA", "LA", "PA") and not (im.mode == "P" and "transparency" in im.info):
        return None
    a = np.asarray(im.convert("RGBA"))[:, :, 3]
    vg = a > 128
    if (~vg).mean() < 0.02 or vg.mean() < 0.005:       # kaum durchsichtig (oder fast leer): Maske nicht aussagekräftig
        return None
    return vg


def _grau(im: Image.Image) -> np.ndarray:
    if im.mode in ("RGBA", "LA", "PA", "P"):
        hg = Image.new("RGBA", im.size, (0, 0, 0, 255))
        im = Image.alpha_composite(hg, im.convert("RGBA"))
    return np.asarray(im.convert("L"), dtype=np.float32)


# ------------------------------------------------------------------------------------------- Beschriftungsleiste
def _leiste(g: np.ndarray, unten: bool = False) -> dict | None:
    """Balken am Rand (oben bzw. unten): überwiegend eine Farbe, mit etwas Schrift darin, und er endet an einer geraden Kante."""
    if unten:
        g = g[::-1]
    h, w = g.shape
    m0 = float(np.median(g[0]))
    nah = np.abs(g - m0) < 20
    anteil_nah = nah.mean(axis=1)
    grenze = int(h * 0.22)
    y = 0                                                  # Ende des Balkens: ab hier drei Zeilen fast ohne Balkenfarbe
    while y < grenze and float(anteil_nah[y: y + 3].max()) >= 0.25:
        y += 1
    hb = y
    if hb < max(3, h * 0.025) or hb >= grenze:
        return None
    if float(anteil_nah[hb - 2: hb].max()) < 0.6:          # Balken endet an einer harten, geraden Kante (Foto: weicher Übergang)
        return None
    band = g[:hb]
    schrift = np.abs(band - m0) > 60                       # helle Schrift auf dunklem Balken – oder umgekehrt
    anteil = float(schrift.mean())
    zeilen_mit = float((schrift.mean(axis=1) > 0.004).mean())
    if not (0.003 <= anteil <= 0.45 and zeilen_mit >= 0.25 and float(nah[:hb].mean()) >= 0.55):
        return None
    return {"hoehe": hb / h, "schrift": round(anteil, 4)}


# ------------------------------------------------------------------------------------------- Bildfelder (Collage)
def _naht(g: np.ndarray, achse: int) -> list[float]:
    """Gerade Trennkanten quer durchs ganze Bild (achse 1: senkrechte Kanten, achse 0: waagerechte). Lage in 0..1."""
    if achse == 0:
        g = g.T
    h, w = g.shape
    if w < 20 or h < 20:
        return []
    d = np.abs(np.diff(g, axis=1)) > 16
    d2 = d[:, :-1] | d[:, 1:]                             # Kante darf beim Verkleinern über zwei Spalten verschmieren
    anteil = d2.mean(axis=0)
    out: list[float] = []
    x = 0
    while x < len(anteil):
        if anteil[x] >= 0.8 and 0.06 * w < x < 0.94 * w:
            ende = x
            while ende + 1 < len(anteil) and anteil[ende + 1] >= 0.8:
                ende += 1
            out.append((x + ende + 2) / 2 / w)
            x = ende + 3
            continue
        x += 1
    # Paare dicht beieinander (schmaler Steg zwischen zwei Feldern) zählen als eine Naht
    zus: list[float] = []
    for p in out:
        if zus and p - zus[-1] < 0.03:
            continue
        zus.append(p)
    return zus


# ------------------------------------------------------------------------------------------- getrennte Objekte
def _inseln(vg: np.ndarray, zaehlt: np.ndarray | None = None) -> list[int]:
    """Größen der zusammenhängenden Vordergrund-Flächen (8er-Nachbarschaft), absteigend.

    ``zaehlt``: nur diese Pixel zählen zur Größe (z. B. ohne Schatten) – zusammenhängend bleibt es trotzdem."""
    h, w = vg.shape
    gesehen = np.zeros_like(vg, dtype=bool)
    groessen = []
    ys, xs = np.nonzero(vg)
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if gesehen[y0, x0]:
            continue
        gesehen[y0, x0] = True
        q = deque([(y0, x0)])
        n = 0
        while q:
            y, x = q.popleft()
            n += 1 if zaehlt is None else int(zaehlt[y, x])
            for dy in (-1, 0, 1):
                yy = y + dy
                if yy < 0 or yy >= h:
                    continue
                for dx in (-1, 0, 1):
                    xx = x + dx
                    if 0 <= xx < w and vg[yy, xx] and not gesehen[yy, xx]:
                        gesehen[yy, xx] = True
                        q.append((yy, xx))
        groessen.append(n)
    return sorted(groessen, reverse=True)


def _vordergrund_ohne_alpha(im: Image.Image, leisten: tuple[float, float]) -> tuple[np.ndarray, np.ndarray] | None:
    """Bei einfarbigem Hintergrund (Rand fast überall gleich): alles, was sich deutlich davon abhebt."""
    a = np.asarray(im.convert("RGB"), dtype=np.float32)
    h, w, _ = a.shape
    oben = int(np.ceil(leisten[0] * h)) + 2 if leisten[0] else 0          # Leiste samt weicher Kante abschneiden
    unten = int(np.ceil(leisten[1] * h)) + 2 if leisten[1] else 0
    a = a[oben: h - unten] if h - unten - oben > 10 else a
    h = a.shape[0]
    rand = np.concatenate([a[:2].reshape(-1, 3), a[-2:].reshape(-1, 3), a[:, :2].reshape(-1, 3), a[:, -2:].reshape(-1, 3)])
    hg = np.median(rand, axis=0)
    if (np.linalg.norm(rand - hg, axis=1) < 28).mean() < 0.85:
        return None                                       # Hintergrund nicht einfarbig: hier lieber nichts behaupten
    vg = np.linalg.norm(a - hg, axis=2) > 40
    # Schatten (gleicher Farbton wie der Boden, nur dunkler) zählen nicht als eigenes Objekt
    verh = a / np.maximum(hg, 8.0)
    mittel = verh.mean(axis=2)
    schatten = (mittel < 0.85) & (np.abs(verh - mittel[:, :, None]).max(axis=2) < 0.1)
    return vg, vg & ~schatten


def _zaehle_objekte(vg: np.ndarray, zaehlt: np.ndarray | None = None) -> int:
    gr = [n for n in _inseln(vg, zaehlt) if n > 0]
    if not gr:
        return 0
    flaeche = vg.size
    return sum(1 for n in gr if n >= max(0.004 * flaeche, 0.12 * gr[0]))


# ------------------------------------------------------------------------------------------- Prüfung
def name_auffaellig(name: str) -> str:
    s = Path(name).stem.lower()
    for n in NAMEN:
        if n in s:
            return n
    return ""


def pruefen(pfad) -> dict:
    """Prüft ein Bild. Rückgabe: {datei, breite, hoehe, verhaeltnis, gruende: [{art, text}], warnen, text}.

    ``art``: „breit“, „felder“, „objekte“, „leiste“, „name“; ``kurz``: Stichwort für die Anzeige. ``warnen`` ist True, sobald es einen Grund gibt."""
    p = Path(pfad)
    try:
        st = p.stat()
        schl = (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        schl = None
    if schl is not None and schl in _cache:
        return _cache[schl]
    gruende: list[dict] = []
    im = _laden(p)
    b, h = im.size
    v = max(b, h) / max(1, min(b, h))
    if v > GRENZE_VERHAELTNIS:
        zahl = f"{v:.1f}".replace(".", ",")
        gruende.append({"art": "breit", "kurz": f"sehr {'breit' if b >= h else 'hoch'} ({zahl} : 1)",
                        "text": (f"Sehr breites Bild ({zahl} : 1)" if b >= h else f"Sehr hohes Bild (1 : {zahl})")
                        + " – oft mehrere Ansichten nebeneinander."})
    n = name_auffaellig(p.name)
    if n:
        gruende.append({"art": "name", "kurz": f"Name „{n}“", "text": f"Der Dateiname enthält „{n}“ – klingt nach einer Übersicht."})
    k = _klein(im, 400)
    g = _grau(k)
    frei = _hat_alpha(k) is not None                      # freigestellt: durchsichtiger Rand ist keine Beschriftungsleiste
    l_oben, l_unten = (None, None) if frei else (_leiste(g), _leiste(g, unten=True))
    if l_oben or l_unten:
        wo = "oben" if l_oben and not l_unten else "unten" if l_unten and not l_oben else "oben und unten"
        gruende.append({"art": "leiste", "kurz": f"Beschriftungsleiste {wo}", "text": f"Beschriftungsleiste {wo} – eingebetteter Text gehört nicht ins Modell."})
    hh = g.shape[0]
    o = int(round((l_oben or {}).get("hoehe", 0) * hh))
    u = int(round((l_unten or {}).get("hoehe", 0) * hh))
    kern = g[o: hh - u] if hh - u - o > 20 else g
    senk = _naht(kern, 1)
    waag = _naht(kern, 0)
    if senk or len(waag) >= 2:                            # eine einzelne waagerechte Kante kann ein Horizont sein
        felder = (len(senk) + 1) * (len(waag) + 1)
        gruende.append({"art": "felder", "kurz": f"mindestens {felder} Bildfelder", "text": f"Das Bild ist in mindestens {felder} Felder geteilt (gerade Trennkanten wie bei einer Collage)."})
    klein = _klein(im, 160)
    vg = _hat_alpha(klein)
    zaehlt = None
    quelle = "Freistellung"
    if vg is None:
        r = _vordergrund_ohne_alpha(klein, ((l_oben or {}).get("hoehe", 0), (l_unten or {}).get("hoehe", 0)))
        vg, zaehlt = r if r is not None else (None, None)
        quelle = "einfarbiger Hintergrund"
    if vg is not None:
        anz = _zaehle_objekte(vg, zaehlt)
        if anz >= 2:
            gruende.append({"art": "objekte", "kurz": f"{anz} getrennte Objekte", "text": f"{anz} getrennte Objekte im Bild (erkannt über {quelle})."})
    erg = {"datei": p.name, "breite": b, "hoehe": h, "verhaeltnis": round(v, 2), "gruende": gruende,
           "warnen": bool(gruende), "text": HAUPTTEXT if gruende else ""}
    if schl is not None:
        if len(_cache) > 200:
            _cache.clear()
        _cache[schl] = erg
    return erg
