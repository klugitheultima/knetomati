"""Schild- und Schrift-Baustein: Schrift als Textur für eine ``sticker_flaeche`` (oder jede Fläche mit UV 0..1).

Reiner Rechenteil (numpy + Pillow, ohne bpy). Schrift ist **DejaVu Sans Condensed Bold** (freie Lizenz), wird nur
gerastert und nie als Schriftdatei mitgeliefert.

    import schild
    s = schild.schild_textur("HOCHSPANNUNG", breite_m=1.2, hoehe_m=0.4, farbe_text="#141312", farbe_grund="#ECB216")
    s["png"]          # PNG-Bytes (sRGB), u nach rechts, v nach oben – passt zur UV der sticker_flaeche
    s["info"]         # Versalhöhe, Kontrast, Zeilen, Prüfung

    schild.auf_glb(g, "Typschild", s)      # in eine GLB (core.dienste.glb_skin.Glb) als Grundfarb-Textur setzen
    p = schild.parole("wagen_1", "EINS ZWEI DREI", "#F2F2EE", "#3D7F45", breite_m=2.4, hoehe_m=1.3)

**Prüfungen** (bei Verstoß ``SchildFehler``, außer ``pruefen=False``):
- *Mindestgröße*: Versalhöhe ≥ ``lese_abstand_m`` / 100 (aus 3 m Abstand also ≥ 3 cm) und ≥ ``min_texel``
  Pixel in der Textur.
- *Kontrast*: Kontrastverhältnis nach WCAG (relative Leuchtdichte) ≥ ``min_kontrast`` (Standard 3,0 für große
  Schrift; kleine Hinweisschrift besser 4,5).
- Zeilenzahl ≤ ``max_zeilen``.

Alterung: ``stufe`` (``neu`` | ``gebraucht`` | ``alt`` | Zahl, None = keine) über ``patina`` – Abrieb an den
Schildkanten, Laufspuren unter Schrauben, Schmutz unten; nach dem Grundsatz „kein Fleck ohne Grund“.
"""
from __future__ import annotations

import io
import math
from pathlib import Path

import numpy as np

SCHRIFT_NAME = "DejaVuSansCondensed-Bold.ttf"
SCHRIFT_ORTE = [Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/dejavu"),
                Path("/usr/share/fonts/TTF"), Path("/usr/local/share/fonts")]


class SchildFehler(ValueError):
    """Schrift zu klein, zu wenig Kontrast oder zu viele Zeilen."""


# ----------------------------------------------------------------------------------------------------------------------
# Farben und Kontrast
# ----------------------------------------------------------------------------------------------------------------------
def farbe_srgb(c):
    """'#RRGGBB' | (r, g, b) 0..255 | (r, g, b) 0..1 -> np.array sRGB 0..1."""
    if isinstance(c, str):
        h = c.lstrip("#")
        if len(h) != 6:
            raise ValueError(f"Farbe {c!r}: erwartet #RRGGBB")
        return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64) / 255.0
    a = np.asarray(c, dtype=np.float64)[:3]
    return a / 255.0 if a.max() > 1.0 else a


def linear(srgb):
    s = np.asarray(srgb, dtype=np.float64)
    return np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)


def srgb(lin):
    c = np.clip(np.asarray(lin, dtype=np.float64), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def leuchtdichte(c):
    """Relative Leuchtdichte (WCAG) einer sRGB-Farbe."""
    lin_ = linear(farbe_srgb(c))
    return float(0.2126 * lin_[0] + 0.7152 * lin_[1] + 0.0722 * lin_[2])


def kontrast(a, b):
    """Kontrastverhältnis 1..21 (WCAG 2): (L_hell + 0,05) / (L_dunkel + 0,05)."""
    la, lb = leuchtdichte(a), leuchtdichte(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def mindest_versal_m(lese_abstand_m=3.0):
    """Kleinste Versalhöhe in m, die aus ``lese_abstand_m`` sicher lesbar ist (Faustregel Abstand / 100)."""
    return float(lese_abstand_m) / 100.0


# ----------------------------------------------------------------------------------------------------------------------
# Schrift
# ----------------------------------------------------------------------------------------------------------------------
def schrift_pfad(name=SCHRIFT_NAME):
    p = Path(name)
    if p.is_file():
        return p
    for ort in SCHRIFT_ORTE:
        if (ort / name).is_file():
            return ort / name
    raise FileNotFoundError(f"Schrift {name} nicht gefunden (Paket fonts-dejavu-core); gesucht in "
                            + ", ".join(str(o) for o in SCHRIFT_ORTE))


def _font(groesse, pfad):
    from PIL import ImageFont
    return ImageFont.truetype(str(pfad), max(4, int(groesse)))


def _zeile_maske(text, groesse_px, pfad, schmal):
    """Graustufenbild (H, W) 0..1 einer Zeile, Grundlinie bei ``versal`` Pixel; liefert (bild, versal_px)."""
    from PIL import Image, ImageDraw
    f = _font(groesse_px, pfad)
    d = ImageDraw.Draw(Image.new("L", (4, 4)))
    b = d.textbbox((0, 0), text, font=f, anchor="ls")
    cap = d.textbbox((0, 0), "H", font=f, anchor="ls")
    versal = -cap[1]
    oben = max(-b[1], versal)                # Umlautpunkte und Akzente ragen über die Versalhöhe
    unter = max(b[3], 0)
    w = max(1, b[2] - min(b[0], 0)) + 4
    h = oben + unter + 4
    img = Image.new("L", (w, h), 0)
    ImageDraw.Draw(img).text((2 - min(b[0], 0), 2 + oben), text, font=f, fill=255, anchor="ls")
    if schmal != 1.0:
        img = img.resize((max(1, int(round(w * schmal))), h), Image.LANCZOS)
    return np.asarray(img, dtype=np.float64) / 255.0, versal, 2 + oben


def zeilen_teilen(text):
    """Text in Zeilen: Liste bleibt, ``\\n`` trennt."""
    if isinstance(text, (list, tuple)):
        return [str(t) for t in text]
    if "\n" in text:
        return text.split("\n")
    return [text]


def _beste_teilung(text):
    w = text.split()
    if len(w) < 2:
        return [text]
    best = None
    for i in range(1, len(w)):
        a, b = " ".join(w[:i]), " ".join(w[i:])
        d = abs(len(a) - len(b))
        if best is None or d < best[0]:
            best = (d, [a, b])
    return best[1]


def _grundlinien(masken, versal, zeilenabstand):
    """Grundlinien je Zeile (Pixel ab Oberkante der ersten Versalie); Zeilen mit Umlautpunkten rücken so weit
    nach unten, dass die Punkte die Zeile darüber nicht berühren."""
    y = [versal]
    for m in masken[1:]:
        ueber = (m[2] - 2) - versal                     # Überstand über die Versalhöhe (Umlaute, Akzente)
        y.append(y[-1] + versal * zeilenabstand + max(0.0, ueber - 0.5 * (zeilenabstand - 1) * versal))
    return y


def _layout(zeilen, innen_w, innen_h, pfad, schmal, zeilenabstand):
    """Größte Schrift, bei der alle Zeilen in innen_w × innen_h Pixel passen. Gibt (groesse, masken, versal)."""
    lo, hi = 4, max(8, int(innen_h * 1.6))
    best = None
    while lo <= hi:
        mid = (lo + hi) // 2
        masken = [_zeile_maske(z, mid, pfad, schmal) for z in zeilen]
        versal = masken[0][1]
        breite = max(m[0].shape[1] for m in masken)
        ueber0 = max(0, masken[0][2] - 2 - versal)       # Umlaute der ersten Zeile
        hoehe = ueber0 + _grundlinien(masken, versal, zeilenabstand)[-1] + max(0, masken[-1][0].shape[0] - masken[-1][2])
        if breite <= innen_w and hoehe <= innen_h:
            best = (mid, masken, versal)
            lo = mid + 1
        else:
            hi = mid - 1
    if best is None:
        masken = [_zeile_maske(z, 4, pfad, schmal) for z in zeilen]
        best = (4, masken, masken[0][1])
    return best


# ----------------------------------------------------------------------------------------------------------------------
# Schild-Textur
# ----------------------------------------------------------------------------------------------------------------------
def schild_textur(text, *, breite_m, hoehe_m, farbe_text="#141312", farbe_grund="#F2F2EE", px_je_m=None,
                  max_px=1024, rand_m=None, rahmen_m=0.0, farbe_rahmen=None, max_zeilen=2, schmal=0.92,
                  zeilenabstand=1.28, ausrichtung="mitte", lese_abstand_m=3.0, min_kontrast=3.0, min_texel=24,
                  stufe=None, schrauben=None, seed=3, schrift=SCHRIFT_NAME, umbrechen=True, pruefen=True):
    """Schild als Bild (sRGB) im Seitenverhältnis der Fläche.

    text:       Zeichenkette (``\\n`` trennt Zeilen) oder Liste von Zeilen. Eine Zeile ohne Umbruch wird bei
                ``umbrechen`` und ``max_zeilen ≥ 2`` an der Leerstelle geteilt, wenn die Schrift dadurch mindestens
                25 % größer wird.
    breite_m, hoehe_m: Maße der Fläche (wie ``sticker_flaeche``).
    px_je_m:    Texel je Meter (Standard: so, dass die längere Seite ``max_px`` hat; Seiten auf Vielfache von 4).
    rand_m:     freier Rand bis zur Schrift (Standard 8 % der kürzeren Seite + Rahmen).
    rahmen_m:   Breite eines Rahmens in ``farbe_rahmen`` (Standard Schriftfarbe) am Schildrand, 0 = keiner.
    schmal:     waagerechte Stauchung der Schrift (1 = normal; schmale Industrieschrift ≈ 0,85–0,92).
    ausrichtung: ``mitte`` | ``links``.
    stufe:      Alterung über ``patina`` (None = keine).
    schrauben:  [(u, v)] 0..1 – dunkle Schraubenköpfe, darunter Laufspuren bei Alterung.

    Rückgabe: {"rgb": (H, W, 3) linear, Zeile 0 = oben (v = 1), "png": bytes, "breite_px", "hoehe_px",
    "info": {text, zeilen, versal_m, versal_px, mindest_versal_m, kontrast, min_kontrast, schrift, stufe, ok,
    fehler}}."""
    from PIL import Image
    if breite_m <= 0 or hoehe_m <= 0:
        raise ValueError("breite_m und hoehe_m > 0")
    pfad = schrift_pfad(schrift)
    if px_je_m is None:
        px_je_m = max_px / max(breite_m, hoehe_m)
    W = max(8, int(round(breite_m * px_je_m / 4)) * 4)
    H = max(8, int(round(hoehe_m * px_je_m / 4)) * 4)
    pxm = W / breite_m
    rand_m = (0.08 * min(breite_m, hoehe_m) + rahmen_m) if rand_m is None else rand_m
    innen_w, innen_h = W - 2 * rand_m * pxm, H - 2 * rand_m * (H / hoehe_m)
    if innen_w <= 8 or innen_h <= 8:
        raise ValueError("Rand zu groß für das Schild")

    zeilen = zeilen_teilen(text)
    if pruefen and len(zeilen) > max_zeilen:
        raise SchildFehler(f"{len(zeilen)} Zeilen > {max_zeilen}")
    groesse, masken, versal = _layout(zeilen, innen_w, innen_h, pfad, schmal, zeilenabstand)
    if umbrechen and len(zeilen) == 1 and max_zeilen >= 2 and " " in zeilen[0]:
        z2 = _beste_teilung(zeilen[0])
        g2 = _layout(z2, innen_w, innen_h, pfad, schmal, zeilenabstand)
        if g2[2] >= versal * 1.25:              # zweizeilig nur, wenn die Schrift deutlich größer wird
            zeilen, (groesse, masken, versal) = z2, g2

    # Schrift setzen (Graustufenmaske), Zeilen senkrecht mittig
    maske = np.zeros((H, W))
    linien = _grundlinien(masken, versal, zeilenabstand)
    ueber0 = max(0, masken[0][2] - 2 - versal)              # Umlautpunkte der ersten Zeile
    oben0 = (H - linien[-1] - ueber0) / 2 + ueber0          # Zeilenblock senkrecht mittig
    for k, (m, _, grund_in_m) in enumerate(masken):
        y0 = int(round(oben0 + linien[k] - grund_in_m))
        if ausrichtung == "links":
            x0 = int(round(rand_m * pxm))
        else:
            x0 = int(round((W - m.shape[1]) / 2))
        ys, xs = slice(max(y0, 0), min(y0 + m.shape[0], H)), slice(max(x0, 0), min(x0 + m.shape[1], W))
        maske[ys, xs] = np.maximum(maske[ys, xs], m[ys.start - y0:ys.stop - y0, xs.start - x0:xs.stop - x0])
    if rahmen_m > 0:
        r0 = max(1, int(round(rahmen_m * pxm * 0.5)))
        rb = max(1, int(round(rahmen_m * pxm)))
        rahmen = np.zeros((H, W))
        rahmen[r0:r0 + rb, r0:W - r0] = 1
        rahmen[H - r0 - rb:H - r0, r0:W - r0] = 1
        rahmen[r0:H - r0, r0:r0 + rb] = 1
        rahmen[r0:H - r0, W - r0 - rb:W - r0] = 1
    else:
        rahmen = np.zeros((H, W))

    ct, cg = linear(farbe_srgb(farbe_text)), linear(farbe_srgb(farbe_grund))
    cr = linear(farbe_srgb(farbe_rahmen)) if farbe_rahmen is not None else ct
    rgb = cg[None, None, :] * (1 - maske[..., None]) + ct[None, None, :] * maske[..., None]
    rgb = rgb * (1 - rahmen[..., None]) + cr[None, None, :] * rahmen[..., None]

    # Schrauben und Alterung (Koordinaten: x = u · breite, y = v · hoehe, Zeile 0 = oben)
    yy, xx = np.mgrid[0:H, 0:W]
    u = (xx + 0.5) / W
    v = 1 - (yy + 0.5) / H
    p = np.stack([u * breite_m, v * hoehe_m, np.zeros_like(u)], -1).reshape(-1, 3)
    schraub = [(float(a) * breite_m, float(b) * hoehe_m) for a, b in (schrauben or [])]
    if stufe is not None:
        import abnutzung as A
        import patina as PA
        pat = PA.patina(stufe, seed=seed)
        n = np.tile([0.0, 0.0, -1.0], (len(p), 1))
        dk = np.minimum(np.minimum(p[:, 0], breite_m - p[:, 0]), np.minimum(p[:, 1], hoehe_m - p[:, 1]))
        tropf = np.zeros(len(p))
        for sx, sy in schraub:
            dx, dy = np.abs(p[:, 0] - sx), sy - p[:, 1]
            tropf = np.maximum(tropf, np.where((dy > 0) & (dy < 0.25), (1 - dy / 0.25) * np.exp(-(dx / 0.012) ** 2), 0))
        # Schilder hängen über dem Boden: kein Spritzschmutz, Gründe sind nur Schildkanten und Schrauben
        mk = pat.masken(p, n, kante=dk, tropf=tropf, boden=-100.0, hoehe=1.0, massstab=0.5)
        f = rgb.reshape(-1, 3) * (1.0 + 0.08 * mk["flecken"])[:, None]
        rost = np.asarray(A.FARBEN_STANDARD["rost"])
        for key, farbe, anteil in (("abplatzer", np.array([0.20, 0.20, 0.19]), 1.0), ("rost", rost, 1.0),
                                   ("laufspur", rost, 0.5), ("schmutz", np.asarray(A.FARBEN_STANDARD["schmutz"]), 0.4),
                                   ("abrieb", np.array([0.33, 0.33, 0.32]), 1.0)):
            t = (mk[key] * anteil)[:, None]
            f = f * (1 - t) + farbe[None, :] * t
        rgb = f.reshape(H, W, 3)
    for sx, sy in schraub:
        d = np.hypot(p[:, 0] - sx, p[:, 1] - sy).reshape(H, W)
        k = np.clip((0.013 - d) / 0.003, 0, 1)[..., None]
        rgb = rgb * (1 - k) + np.array([0.12, 0.11, 0.10]) * k
    rgb = np.clip(rgb, 0, 1)

    # Prüfungen
    versal_m = versal / pxm
    k = kontrast(farbe_text, farbe_grund)
    fehler = []
    if versal_m < mindest_versal_m(lese_abstand_m) - 1e-9:
        fehler.append(f"Schrift zu klein: Versalhöhe {versal_m * 100:.1f} cm < {mindest_versal_m(lese_abstand_m) * 100:.1f}"
                      f" cm (lesbar aus {lese_abstand_m:g} m)")
    if versal < min_texel:
        fehler.append(f"Schrift zu grob gerastert: {versal} px Versalhöhe < {min_texel} px (px_je_m erhöhen)")
    if k < min_kontrast:
        fehler.append(f"Kontrast {k:.2f} < {min_kontrast:g}")
    if len(zeilen) > max_zeilen:
        fehler.append(f"{len(zeilen)} Zeilen > {max_zeilen}")
    if pruefen and fehler:
        raise SchildFehler("; ".join(fehler))
    img = Image.fromarray(np.round(srgb(rgb) * 255).astype(np.uint8), "RGB")
    b = io.BytesIO()
    img.save(b, "PNG", optimize=True)
    info = {"text": "\n".join(zeilen), "zeilen": zeilen, "versal_m": round(versal_m, 4), "versal_px": int(versal),
            "mindest_versal_m": mindest_versal_m(lese_abstand_m), "lese_abstand_m": lese_abstand_m,
            "kontrast": round(k, 2), "min_kontrast": min_kontrast, "schrift": pfad.name, "schriftgroesse_px": groesse,
            "breite_m": breite_m, "hoehe_m": hoehe_m, "px_je_m": round(pxm, 2),
            "farbe_text": _hex(farbe_text), "farbe_grund": _hex(farbe_grund),
            "stufe": stufe if stufe is None or isinstance(stufe, str) else float(stufe), "ok": not fehler,
            "fehler": fehler}
    return {"rgb": rgb, "png": b.getvalue(), "breite_px": W, "hoehe_px": H, "info": info}


def _hex(c):
    s = np.round(farbe_srgb(c) * 255).astype(int)
    return "#%02X%02X%02X" % tuple(s)


def parole(modell_id, text, farbe_text, farbe_grund, *, breite_m, hoehe_m, max_zeilen=2, stufe="gebraucht",
           **kw):
    """Parole als Schild: Großbuchstaben, fette schmale serifenlose Schrift, höchstens ``max_zeilen`` Zeilen,
    deckend (keine Leuchtschrift). Material ``<modell_id>_Parole``. Gibt ``schild_textur`` + ``material`` und
    ``extras`` (für Knoten/Material) zurück."""
    zeilen = zeilen_teilen(text)
    if any(z != z.upper() for z in zeilen):
        raise SchildFehler("Parolen stehen in Großbuchstaben")
    kw.setdefault("schmal", 0.86)
    kw.setdefault("rand_m", 0.07 * min(breite_m, hoehe_m))
    s = schild_textur(text, breite_m=breite_m, hoehe_m=hoehe_m, farbe_text=farbe_text, farbe_grund=farbe_grund,
                      max_zeilen=max_zeilen, stufe=stufe, **kw)
    mat = f"{modell_id}_Parole"
    s["material"] = mat
    s["extras"] = {"rolle": "parole", "text": s["info"]["text"], "zeilen": s["info"]["zeilen"],
                   "farbe_text": s["info"]["farbe_text"], "farbe_grund": s["info"]["farbe_grund"], "material": mat,
                   "leuchtet": False}
    return s


# ----------------------------------------------------------------------------------------------------------------------
# In eine GLB setzen
# ----------------------------------------------------------------------------------------------------------------------
def auf_glb(g, material, schild, rauheit=0.7, metall=0.0):
    """Schild-Textur als Grundfarbe in das Material ``material`` einer ``glb_skin.Glb`` setzen (deckend, Faktor 1,
    Sampler CLAMP). Alle Primitive mit diesem Material brauchen UV 0..1 (``sticker_flaeche`` hat sie)."""
    mats = g.j.get("materials", [])
    m = next((x for x in mats if x.get("name") == material), None)
    if m is None:
        raise ValueError(f"Material {material!r} nicht in der GLB")
    mi = mats.index(m)
    for mesh in g.j.get("meshes", []):
        for pr in mesh["primitives"]:
            if pr.get("material") == mi and "TEXCOORD_0" not in pr["attributes"]:
                raise ValueError(f"Material {material!r}: Primitive ohne UV (TEXCOORD_0)")
    bild = g.bild_neu(schild["png"], name=material)
    g.j.setdefault("samplers", []).append({"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071})
    g.j.setdefault("textures", []).append({"sampler": len(g.j["samplers"]) - 1, "source": bild, "name": material})
    pbr = m.setdefault("pbrMetallicRoughness", {})
    pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
    pbr["baseColorTexture"] = {"index": len(g.j["textures"]) - 1}
    pbr["metallicFactor"] = float(metall)
    pbr["roughnessFactor"] = float(rauheit)
    m["alphaMode"] = "OPAQUE"
    m.pop("alphaCutoff", None)
    for k in ("emissiveTexture", "emissiveFactor"):
        m.pop(k, None)
    ex = m.setdefault("extras", {})
    ex.setdefault("knetomati", {})["schild"] = {k: schild["info"][k] for k in
                                                ("text", "versal_m", "kontrast", "schrift", "stufe")}
    if "extras" in schild:
        ex["knetomati"]["schild"].update(schild["extras"])
    return mi


def in_blender(material, schild):
    """In Blender: Schild-Textur in ein vorhandenes Material hängen (deckend). Gibt das Bild zurück."""
    import abnutzung as A
    img = A.bild_anlegen(material.name + "_schild", schild["rgb"][::-1].copy())   # Blender: Zeile 0 unten
    A.material_mit_textur(material, img)
    try:
        material.surface_render_method = "DITHERED"
    except Exception:
        pass
    try:
        material.blend_method = "OPAQUE"
    except Exception:
        pass
    b = material.node_tree.nodes.get("Principled BSDF")
    if b is not None:
        b.inputs["Alpha"].default_value = 1.0
    return img


def lesbar_aus(versal_m, abstand_m, bild_hoehe_px=1080, sichtfeld_grad=60.0):
    """Versalhöhe in Bildschirmpixeln aus ``abstand_m`` (zur Abschätzung im Prüfbild)."""
    winkel = 2 * math.degrees(math.atan(versal_m / 2 / max(abstand_m, 1e-6)))
    return winkel / sichtfeld_grad * bild_hoehe_px
