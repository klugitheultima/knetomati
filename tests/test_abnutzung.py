"""Abnutzung/Verwitterung (werkzeuge/blender/abnutzung.py): Rechenteil ohne Blender."""
import sys
from pathlib import Path

import numpy as np

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import abnutzung as A  # noqa: E402


def wuerfel(k=1.0):
    """Würfel 0..k mit getrennten Ecken je Fläche (wie glTF), Dreiecke nach außen orientiert."""
    P, I = [], []
    seiten = [[(k, 0, 0), (k, k, 0), (k, k, k), (k, 0, k)],
              [(0, 0, k), (0, k, k), (0, k, 0), (0, 0, 0)],
              [(0, k, 0), (0, k, k), (k, k, k), (k, k, 0)],
              [(0, 0, 0), (k, 0, 0), (k, 0, k), (0, 0, k)],
              [(0, 0, k), (k, 0, k), (k, k, k), (0, k, k)],
              [(k, 0, 0), (0, 0, 0), (0, k, 0), (k, k, 0)]]
    for q in seiten:
        o = len(P)
        P += q
        I += [(o, o + 1, o + 2), (o, o + 2, o + 3)]
    return np.array(P, float), np.array(I)


def punkte(n=4000, seed=1):
    rng = np.random.RandomState(seed)
    return rng.uniform(-2, 2, (n, 3))


def test_rauschen_bereich_und_wiederholbar():
    p = punkte()
    a = A.rauschen(p, 3.0, seed=5)
    b = A.rauschen(p, 3.0, seed=5)
    c = A.rauschen(p, 3.0, seed=6)
    assert np.array_equal(a, b)
    assert not np.allclose(a, c)
    assert a.min() >= 0.0 and a.max() <= 1.0
    assert 0.3 < a.mean() < 0.7 and a.std() > 0.05


def test_schwelle_mit_feld_als_grenze():
    x = np.linspace(0, 1, 11)
    assert np.allclose(A.schwelle(x, 0.4, 0.6)[[0, 10]], [0, 1])
    g = np.full(11, 0.5)
    r = A.schwelle(x, g, g)                     # gleiche Grenzen: harte Stufe, kein Fehler
    assert r[0] == 0 and r[-1] == 1


def test_scharfe_kanten_wuerfel():
    pos, tris = wuerfel()
    vp, vt, abb = A.verschweissen(pos, tris)
    assert len(vp) == 8 and abb.shape == (24,)
    konvex, konkav = A.scharfe_kanten(vp, vt)
    assert len(konvex) == 12 and len(konkav) == 0   # Flächendiagonalen sind nicht scharf
    km = A.kantenmass(vp, vt)
    assert np.all(km == 1.0)                         # jede Würfelecke liegt auf einer Kante


def test_innenkante_ist_konkav():
    # Zwei Flächen im rechten Winkel nach innen (L-Profil von innen gesehen): Boden y=0 und Wand x=0, Normalen nach innen
    P = np.array([(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1), (0, 1, 0), (0, 1, 1)], float)
    T = np.array([(0, 3, 2), (0, 2, 1), (0, 4, 5), (0, 5, 3)])
    konvex, konkav = A.scharfe_kanten(P, T)
    innen = [s for s in konkav if np.allclose(s[:, 0], 0) and np.allclose(s[:, 1], 0)]
    assert len(innen) == 1


def test_abstand_zu_strecken():
    s = np.array([[[0, 0, 0], [1, 0, 0]]], float)
    p = np.array([[0.5, 0.1, 0], [2, 0, 0], [0.5, 5, 0]])
    d = A.abstand_zu_strecken(p, s, radius=0.5)
    assert np.allclose(d, [0.1, 0.5, 0.5])          # über radius -> radius
    assert np.allclose(A.abstand_zu_strecken(p, np.zeros((0, 2, 3)), radius=0.3), 0.3)


def test_unter_kanten_nur_darunter():
    kante = np.array([[[0, 1, 0], [1, 1, 0]]], float)
    p = np.array([[0.5, 0.9, 0], [0.5, 0.7, 0], [0.5, 1.2, 0], [0.5, 0.9, 0.2]])
    n = np.tile([0, 0, -1.0], (4, 1))
    w = A.unter_kanten(p, n, kante, laenge=0.4, quer=0.01)
    assert w[0] > w[1] > 0                           # direkt darunter stärker als weiter unten
    assert w[2] == 0 and w[3] == 0                   # über der Kante bzw. seitlich daneben nichts


def _masken(stufe):
    pos, tris = wuerfel()
    vp, vt, _ = A.verschweissen(pos, tris)
    konvex, _ = A.scharfe_kanten(vp, vt)
    rng = np.random.RandomState(3)
    # Punkte auf der Vorderseite (z = 0, Normale -Z)
    p = np.c_[rng.uniform(0, 1, 3000), rng.uniform(0, 1, 3000), np.zeros(3000)]
    n = np.tile([0, 0, -1.0], (3000, 1))
    kante = A.abstand_zu_strecken(p, konvex, radius=0.2)
    tropf = A.unter_kanten(p, n, konvex, laenge=0.5, quer=0.6)
    return p, A.masken(p, n, stufe, kante=kante, tropf=tropf, boden=0.0, hoehe=1.0, seed=2)


def test_masken_steigen_mit_stufe():
    namen = ("abrieb", "abplatzer", "rost", "laufspur", "schmutz")
    _, neu = _masken(A.STUFEN["neu"])
    _, alt = _masken(A.STUFEN["alt"])
    for k in namen:
        assert alt[k].mean() > neu[k].mean(), k
        assert 0.0 <= alt[k].min() and alt[k].max() <= 1.0, k
    assert neu["rost"].mean() < 0.02                 # neu: praktisch kein Rost


def test_masken_schmutz_unten_mehr_als_oben():
    p, mk = _masken(0.6)
    unten = mk["schmutz"][p[:, 1] < 0.15].mean()
    oben = mk["schmutz"][p[:, 1] > 0.85].mean()
    assert unten > oben


def test_lack_farbe_und_vertex_faktor():
    _, mk = _masken(0.5)
    rgb, rau, met, h = A.lack_farbe((0.2, 0.3, 0.1), mk, stufe=0.5)
    N = len(mk["abrieb"])
    assert rgb.shape == (N, 3) and rau.shape == met.shape == h.shape == (N,)
    assert rgb.min() >= 0 and rgb.max() <= 1 and rau.min() >= 0 and rau.max() <= 1
    assert h.max() <= 1e-9                            # Abplatzer/Rost liegen tiefer, nie höher
    f = A.vertex_faktor(mk)
    assert f.shape == (N, 3) and f.min() >= 0 and f.max() <= 1


def test_uv_rastern_deckt_dreieck_ab():
    tri = np.array([[[0.1, 0.1], [0.9, 0.1], [0.1, 0.9]]])
    w, b = A.uv_rastern(tri, 64)
    belegt = w >= 0
    anteil = belegt.mean()
    assert abs(anteil - 0.32) < 0.04                  # Fläche des Dreiecks = 0,32
    assert np.allclose(b[belegt].sum(-1), 1.0)


def test_ausdehnen_fuellt_nachbarn():
    bild = np.zeros((8, 8))
    belegt = np.zeros((8, 8), bool)
    bild[4, 4], belegt[4, 4] = 1.0, True
    r = A.ausdehnen(bild, belegt, schritte=2)
    assert r[4, 6] == 1.0 and r[4, 7] == 0.0


def test_hoehe_zu_normalen_flach_und_geneigt():
    n = A.hoehe_zu_normalen(np.zeros((8, 8)))
    assert np.allclose(n, [0.5, 0.5, 1.0])
    rampe = np.tile(np.arange(16, dtype=float) * 0.1, (16, 1))   # steigt nach +u
    n = A.hoehe_zu_normalen(rampe)
    assert n[8, 8, 0] < 0.5                                       # Normale kippt gegen den Anstieg


def test_kachel_rauschen_und_gewebe_nahtlos():
    r = A.kachel_rauschen_2d(64, (2, 4), seed=1)
    assert r.shape == (64, 64) and 0 <= r.min() and r.max() <= 1
    # nahtlos: Sprung über den Rand nicht größer als zwischen Nachbarn im Innern
    innen = np.abs(np.diff(r, axis=1)).max()
    assert np.abs(r[:, 0] - r[:, -1]).max() <= innen * 1.01 + 1e-9
    h, ton = A.gewebe(64, 8, seed=2)
    assert h.shape == ton.shape == (64, 64)
    assert np.allclose(h[:, :16], h[:, 16:32])        # Bindung wiederholt sich alle zwei Fäden (2 × 8 Pixel)
    assert 0 <= h.min() and h.max() <= 1
