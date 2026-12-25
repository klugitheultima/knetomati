"""Verschmutzung/Gebrauchsspuren (werkzeuge/blender/verschmutzung.py): reiner Rechenteil ohne Blender."""
import sys
from pathlib import Path

import numpy as np

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import verschmutzung as V  # noqa: E402


def kasten(x0, y0, z0, x1, y1, z1, material="Lack"):
    """Quader mit getrennten Ecken je Fläche (wie glTF an harten Kanten), Normalen nach außen."""
    P, I, N = [], [], []
    seiten = [((1, 0, 0), [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]),
              ((-1, 0, 0), [(x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (x0, y0, z0)]),
              ((0, 1, 0), [(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)]),
              ((0, -1, 0), [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)]),
              ((0, 0, 1), [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),
              ((0, 0, -1), [(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)])]
    for n, q in seiten:
        o = len(P)
        P += q
        N += [n] * 4
        I += [(o, o + 1, o + 2), (o, o + 2, o + 3)]
    return {"material": material, "positionen": np.array(P, float), "indizes": np.array(I),
            "normalen": np.array(N, float)}


def flaeche(pos, tri):
    a, b, c = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    return 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()


def test_verfeinern_erhaelt_flaeche_und_teilt_lange_kanten():
    k = kasten(0, 0, 0, 0.1, 3, 12)
    pos, idx, attr = V.verfeinern(k["positionen"], k["indizes"], (1.0, 0.5), {"normalen": k["normalen"]})
    tri = idx.reshape(-1, 3)
    assert abs(flaeche(pos, tri) - flaeche(k["positionen"], k["indizes"])) < 1e-9
    e = pos[tri[:, [1, 2, 0]]] - pos[tri]
    lh, lv = np.hypot(e[..., 0], e[..., 2]), np.abs(e[..., 1])
    assert (np.sqrt((lh / 1.0) ** 2 + (lv / 0.5) ** 2) <= 1.0 + 1e-9).all()
    assert len(attr["normalen"]) == len(pos)
    # konform: jede innere Kante gehört zu genau zwei Dreiecken derselben Fläche (keine T-Stöße)
    schl = np.round(pos / 1e-6).astype(np.int64)
    _, vid = np.unique(schl, axis=0, return_inverse=True)
    kanten = np.sort(vid.reshape(-1)[tri][:, [[0, 1], [1, 2], [2, 0]]], axis=2).reshape(-1, 2)
    _, anz = np.unique(kanten, axis=0, return_counts=True)
    assert set(anz.tolist()) <= {1, 2}


def test_verfeinern_laesst_schmale_leisten_grob():
    k = kasten(0, 0, 0, 0.05, 0.08, 12)
    pos, idx, _ = V.verfeinern(k["positionen"], k["indizes"], (1.0, 0.5), min_breite=0.3)
    assert len(idx) // 3 == 12


def test_scharfe_kanten_ohne_ebene_teilungen():
    k = kasten(0, 0, 0, 1, 1, 1)
    T = k["positionen"][k["indizes"]]
    assert len(V.scharfe_kanten(T)) == 12
    # verfeinerte Würfel: weiterhin nur die 12 Würfelkanten (in Stücken), keine inneren Kanten
    pos, idx, _ = V.verfeinern(k["positionen"], k["indizes"], 0.3)
    s = V.scharfe_kanten(pos[idx.reshape(-1, 3)])
    mitte = s.mean(1)
    auf_kante = (np.isclose(mitte, 0) | np.isclose(mitte, 1)).sum(1) >= 2
    assert auf_kante.all() and len(s) > 12


def test_farben_regeln_unten_kante_oben():
    wand = kasten(0, 0, 0, 0.1, 3, 10)
    pos, idx, attr = V.verfeinern(wand["positionen"], wand["indizes"], 0.25, {"normalen": wand["normalen"]})
    kanten = V.scharfe_kanten(wand["positionen"][wand["indizes"]])
    c = V.farben(pos, attr["normalen"], {"schlieren": 0.0, "schmutz_hoehe": 1.5}, kanten=kanten)
    h = c.mean(1)
    aussen = np.isclose(attr["normalen"][:, 0], 1)
    unten = aussen & (pos[:, 1] < 0.2) & (np.abs(pos[:, 2] - 5) < 1)
    mitte = aussen & (np.abs(pos[:, 1] - 2.0) < 0.15) & (np.abs(pos[:, 2] - 5) < 1)
    rand = aussen & (np.abs(pos[:, 1] - 2.0) < 0.15) & (pos[:, 2] < 0.01)
    assert h[unten].mean() < h[mitte].mean() - 0.05            # Bodenschmutz
    assert h[rand].mean() < h[mitte].mean() - 0.02             # Kante
    assert (c <= 1.0).all() and (c > 0).all()
    # Oberseite sammelt Ablagerung, Unterseite dunkler als senkrechte Wand in gleicher Höhe
    k = kasten(0, 2.0, 0, 1, 2.2, 1)
    c2 = V.farben(k["positionen"], k["normalen"], {"schlieren": 0.0, "schmutz_hoehe": 0.5})
    oben = c2[k["normalen"][:, 1] > 0.5].mean()
    seite = c2[np.abs(k["normalen"][:, 0]) > 0.5].mean()
    unter = c2[k["normalen"][:, 1] < -0.5].mean()
    assert oben < seite and unter < seite


def test_griffstelle_und_staerke_null():
    k = kasten(0, 0, 0, 1, 3, 1)
    pos, idx, attr = V.verfeinern(k["positionen"], k["indizes"], 0.2, {"normalen": k["normalen"]})
    p = {"schlieren": 0.0, "schmutz_staerke": 0.0, "griffstellen": [(1.0, 1.5, 0.5, 0.4)]}
    c = V.farben(pos, attr["normalen"], p).mean(1)
    nah = np.linalg.norm(pos - [1.0, 1.5, 0.5], axis=1) < 0.1
    fern = np.linalg.norm(pos - [1.0, 1.5, 0.5], axis=1) > 0.6
    assert c[nah].mean() < c[fern].mean() - 0.1
    assert np.allclose(V.farben(pos, attr["normalen"], p, staerke=0.0), 1.0)


def test_verschmutzen_primitive_regeln_und_laeufer():
    wand = kasten(0, 1, -5, 0.1, 3.5, 5, "Lack")
    licht = kasten(0.1, 1.2, 4.6, 0.15, 1.3, 4.8, "Licht")
    out = V.verschmutzen([wand, licht], {"max_kante": (1.0, 0.6)},
                         {"Licht": 0.0, "Lack": {"laeufer": True}})
    lack, li = out
    assert lack["farben"].shape == (len(lack["positionen"]), 3) and len(lack["indizes"]) > 12 * 3
    assert np.allclose(li["farben"], 1.0) and li.get("uv") is None
    uv = lack["uv"]
    assert uv.shape == (len(lack["positionen"]), 2)
    assert uv[:, 1].min() >= 0.0 and uv[:, 1].max() <= 1.0
    seite = np.isclose(lack["normalen"][:, 0], 1)
    oben = seite & np.isclose(lack["positionen"][:, 1], 3.5)
    unten = seite & np.isclose(lack["positionen"][:, 1], 1.0)
    assert uv[oben, 1].max() < 0.01 and uv[unten, 1].min() > 0.99


def test_laeufer_textur_nahtlos_und_neutrale_raender():
    t = V.laeufer_textur(256, 128, seed=2, neutral=0.5)
    assert t.shape == (128, 256, 3)
    n = V._K.neutral_gespeichert(0.5)[1]                             # linear 0,5 -> sRGB 188 -> 0,5029
    assert np.allclose(t[:3], n) and np.allclose(t[-3:], n)
    assert np.abs(t[:, 0] - t[:, -1]).max() < 0.25                # waagerecht ohne harten Sprung
    assert (t[..., 0] > 0.55).any() and (t[..., 0] < 0.45).any()  # Rost heller, Schmutz dunkler
    f = V.material_faktor([0.03, 0.04, 0.05, 1.0], 0.5)
    assert np.allclose(f, [0.03 / n, 0.04 / n, 0.05 / n, 1.0])
    assert V.material_faktor([0.8, 0.8, 0.8, 1.0], 0.5)[0] == 1.0


def test_deterministisch():
    k = kasten(0, 0, 0, 1, 2, 3)
    a = V.verschmutzen([k], {"seed": 4})
    b = V.verschmutzen([k], {"seed": 4})
    assert np.array_equal(a[0]["farben"], b[0]["farben"])
