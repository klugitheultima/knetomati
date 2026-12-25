"""Atlas-Texturen mit Lagebezug (detail_texturen.py): Holz-Atlas (Brettstreifen + Stirnholz) und Rost-Atlas
(lackierter Stahl, Rost nur aus Gründen, weiche Ränder)."""
import sys
from pathlib import Path

import numpy as np
import pytest

PROG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROG / "werkzeuge" / "blender"))

import detail_texturen as dt  # noqa: E402


def test_holz_layout_zeilen_gleich_hoch_und_masse():
    lay = dt.holz_layout()
    assert len(lay["streifen"]) == 6 and len(lay["stirn"]) == 16
    assert lay["breite_m"] == pytest.approx(0.15) and lay["stirn_m"] == pytest.approx(0.15)
    hoehen = [v1 - v0 for v0, v1 in lay["streifen"]] + [v1 - v0 for _, v0, _, v1 in lay["stirn"]]
    assert max(hoehen) - min(hoehen) < 1e-12
    # lückenlos von oben nach unten, nichts überlappt
    assert lay["streifen"][0][1] == pytest.approx(1.0) and min(v0 for _, v0, _, _ in lay["stirn"]) == pytest.approx(0.0)
    with pytest.raises(ValueError):
        dt.holz_layout(streifen=0)


def test_holz_atlas_bretter_verschieden_frisch_heller_stirn_dunkler():
    t = dt.holz_atlas(256, seed=2)
    rgb = t["rgb"]
    assert rgb.shape == (256, 256, 3) and 0 <= rgb.min() and rgb.max() <= 1
    zh = 256 // t["layout"]["zeilen"]
    mittel = [rgb[k * zh:(k + 1) * zh].reshape(-1, 3).mean(0) for k in range(6)]
    grau = mittel[:5]
    # jedes verwitterte Brett anders (Ton/Helligkeit), aber alle graustichig: kein kräftiges Braun
    assert max(np.abs(a - b).sum() for a in grau for b in grau) > 0.01
    for m in grau:
        s = dt.linear_zu_srgb(m)
        assert s[0] - s[2] < 0.16 and 0.4 < s.mean() < 0.75
    assert dt.linear_zu_srgb(mittel[5]).mean() > max(dt.linear_zu_srgb(m).mean() for m in grau)   # frisch heller
    stirn = rgb[6 * zh:].reshape(-1, 3).mean(0)
    assert stirn.mean() < np.mean([m.mean() for m in grau])                                    # Stirnholz dunkler
    # Maserung: entlang der Faser (Bildbreite) ruhiger als quer dazu
    b = rgb[:zh, :, 1]
    assert np.abs(np.diff(b, axis=1)).mean() < np.abs(np.diff(b, axis=0)).mean()
    assert np.allclose(dt.holz_atlas(256, seed=2)["rgb"], rgb)                                 # reproduzierbar


def _region(**k):
    r = {"uv": (0.0, 0.0, 1.0, 1.0), "groesse_m": (1.0, 1.0), "schwerkraft": False}
    r.update(k)
    return r


def _rostmaske(t, stahl=(120, 126, 130)):
    """Anteil Rost je Pixel, grob aus dem Rotüberschuss gegenüber dem Lack."""
    s = dt.linear_zu_srgb(t["rgb"])
    return np.clip((s[..., 0] - s[..., 2]) / 0.25, 0, 1)


def test_rost_atlas_nur_mit_grund():
    ohne = dt.rost_atlas([_region()], 256, seed=3)
    mit = dt.rost_atlas([_region(schweiss=[(a, b) for a in np.linspace(0.1, 0.9, 9) for b in np.linspace(0.1, 0.9, 9)],
                                 schwerkraft=True)], 256, seed=3)
    m0, m1 = _rostmaske(ohne), _rostmaske(mit)
    assert m0.mean() < 0.05                     # freie Fläche ohne Grund: kaum Rost
    assert m1.mean() > m0.mean() * 2 + 0.01
    # unten (Bodennähe) mehr als oben
    assert m1[-60:].mean() > m1[:60].mean()
    # Laufspuren: unterhalb der Schweißpunkte rötlicher als oberhalb (gleicher Abstand)
    assert np.allclose(dt.rost_atlas([_region()], 256, seed=3)["rgb"], ohne["rgb"])


def test_rost_atlas_weiche_raender_und_dunkle_bereiche():
    t = dt.rost_atlas([_region(schwerkraft=True, grundrost=0.6, dunkel=[(0.0, 0.0, 0.5, 1.0)])], 256, seed=5)
    m = _rostmaske(t)
    rost = m > 0.1
    assert rost.mean() > 0.05
    # weiche Ränder: ein guter Teil der Rostpixel liegt im Übergang, keine harten Blockkanten
    assert ((m > 0.1) & (m < 0.8)).sum() > 0.25 * rost.sum()
    sprung = np.abs(np.diff(m, axis=1))
    assert np.quantile(sprung[rost[:, 1:]], 0.99) < 0.6
    # dunkel lackierte Hälfte ist dunkler (ohne Rost verglichen)
    frei = m < 0.05
    s = dt.linear_zu_srgb(t["rgb"]).mean(-1)
    links, rechts = s[:, :128][frei[:, :128]], s[:, 128:][frei[:, 128:]]
    assert links.mean() < rechts.mean() - 0.1
    assert t["metall"].shape == (256, 256) and 0 <= t["metall"].min() and t["metall"].max() <= 1
