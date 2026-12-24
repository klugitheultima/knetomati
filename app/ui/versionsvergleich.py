"""„Was ist anders?“ – vergleicht zwei Versionen eines Modells anhand der Manifeste und erklärt es in einfachen Worten.

Reine Rechenfunktion ohne Oberfläche, damit 3D-Ansicht und „Entscheiden“ dasselbe sagen.
"""

from __future__ import annotations


def _m(zahl) -> str:
    return f"{zahl:.2f}".replace(".", ",")


def _masse_text(masse) -> str:
    return " × ".join(_m(x) for x in masse) + " m"


def _gleich(a, b, tol=0.02) -> bool:
    return all(abs(x - y) <= tol * max(abs(x), abs(y), 1e-9) for x, y in zip(a, b))


def _tausend(n) -> str:
    return f"{int(n):,}".replace(",", " ")


def unterschiede(neu: dict, alt: dict | None, name_neu="", name_alt="") -> list[str]:
    """Liste kurzer Sätze: was an ``neu`` anders ist als an ``alt``. Leere Liste = nichts Messbares anders."""
    if not alt:
        return []
    out: list[str] = []
    mn, ma = neu.get("masse_m"), alt.get("masse_m")
    if mn and ma and len(mn) == 3 and len(ma) == 3:
        if _gleich(mn, ma):
            pass
        elif _gleich([mn[0], mn[1], mn[2]], [ma[2], ma[1], ma[0]]):
            out.append("um 90° gedreht (Länge und Breite getauscht)")
        else:
            out.append(f"Maße {_masse_text(mn)} (vorher {_masse_text(ma)})")
    if (neu.get("massanpassung") or {}).get("gedreht_90") and not any("gedreht" in t for t in out):
        out.append("beim Anpassen der Maße um 90° gedreht")
    tn, ta = neu.get("dreiecke"), alt.get("dreiecke")
    if tn is not None and ta is not None and tn != ta:
        out.append(f"Dreiecke {_tausend(tn)} (vorher {_tausend(ta)})")
    pn, pa = neu.get("parameter") or {}, alt.get("parameter") or {}
    if pn.get("aufloesung") and pa.get("aufloesung") and pn["aufloesung"] != pa["aufloesung"]:
        out.append(f"Auflösung {pn['aufloesung']} (vorher {pa['aufloesung']})")
    if pn.get("seed") is not None and pa.get("seed") is not None and pn["seed"] != pa["seed"]:
        out.append(f"Zufallswert {pn['seed']} (vorher {pa['seed']}) – die KI hat neu gewürfelt")
    matn, mata = set(neu.get("materialien") or []), set(alt.get("materialien") or [])
    if matn != mata:
        dazu, weg = sorted(matn - mata), sorted(mata - matn)
        if dazu or weg:
            out.append("Materialien: " + ", ".join(["+" + d for d in dazu] + ["−" + w for w in weg]))
    if (neu.get("materialzuordnung") or {}).get("plaetze") != (alt.get("materialzuordnung") or {}).get("plaetze") \
            and neu.get("materialzuordnung") and not any(t.startswith("Materialien") for t in out):
        out.append("Materialien neu zugeordnet")
    if (neu.get("anweisung") or "") != (alt.get("anweisung") or ""):
        out.append("andere Anweisung")
    return out


def vergleichstext(neu: dict, alt: dict | None, v_neu: int, v_alt: int | None) -> str:
    """Ein Satz für die Chip-Zeile über der Versionsleiste."""
    if alt is None or v_alt is None:
        return f"v{v_neu} ist die erste Version."
    liste = unterschiede(neu, alt)
    if liste:
        return f"v{v_neu} gegenüber v{v_alt}: " + " · ".join(liste)
    sd = (neu.get("parameter") or {}).get("seed")
    zusatz = f" Gleicher Zufallswert ({sd}) – bei gleichem Bild kommt dieselbe Form heraus." if sd is not None and \
        sd == (alt.get("parameter") or {}).get("seed") else ""
    return f"v{v_neu} gegenüber v{v_alt}: gleiche Maße, Dreiecke und Einstellungen – darum sehen beide fast gleich aus." + zusatz


# ---------------------------------------------------------------------------------------------- Kennzahlen nebeneinander
def _teile(glb_pfad) -> tuple[int, int]:
    """(sichtbare Teile, Kollisionskörper) aus den Knoten der GLB. Ein Teil = ein Knoten mit Netz."""
    from app import kern
    g = kern.modul("glb")
    if g is None:
        return 0, 0
    try:
        j = g._json_chunk(glb_pfad)
    except Exception:  # noqa: BLE001
        return 0, 0
    teile = koll = 0
    for n in j.get("nodes", []):
        if "mesh" not in n:
            continue
        name = n.get("name", "")
        if g.nur_kollision(name) or "_kollision" in name.lower() or name.lower().endswith(("-col", "-colonly")):
            koll += 1
        else:
            teile += 1
    return teile or (1 if j.get("meshes") else 0), koll


def kennzahlen(vd) -> dict:
    """Kennzahlen einer Version für den Vergleich: Dreiecke, Maße, Teile, Kollisionskörper, Materialien, Status."""
    from pathlib import Path
    from app import kern
    vd = Path(vd)
    man = kern.wert("versionen.manifest_lesen", vd, standard={}) or {}
    glb = vd / "modell.glb"
    gi = kern.wert("glb.info", glb, standard=None) if glb.is_file() else None
    teile, koll = _teile(glb) if glb.is_file() else (0, 0)
    return {"dreiecke": (gi or {}).get("dreiecke", man.get("dreiecke")),
            "masse": (gi or {}).get("masse") or man.get("masse_m"),
            "teile": teile, "kollision": koll,
            "materialien": list((gi or {}).get("materialien") or man.get("materialien") or []),
            "status": man.get("status", ""), "manifest": man}


def kennzahlen_zeilen(a: dict, b: dict) -> list[tuple[str, str, str, bool]]:
    """Zeilen für die Vergleichstabelle: (Name, Wert links, Wert rechts, unterschiedlich?)."""
    def tri(k):
        return _tausend(k["dreiecke"]) if k.get("dreiecke") is not None else "–"

    def masse(k):
        return _masse_text(k["masse"]) if k.get("masse") and len(k["masse"]) == 3 else "–"

    def teile(k):
        t = str(k.get("teile", 0))
        return t + (f" (+{k['kollision']} Kollision)" if k.get("kollision") else "")

    def mat(k):
        m = k.get("materialien") or []
        if not m:
            return "keine"
        return f"{len(m)}: " + ", ".join(m[:2]) + (" …" if len(m) > 2 else "")

    zeilen = []
    for name, f, gleich in (("Dreiecke", tri, lambda: a.get("dreiecke") == b.get("dreiecke")),
                            ("Maße", masse, lambda: bool(a.get("masse") and b.get("masse")) and _gleich(a["masse"], b["masse"])),
                            ("Teile", teile, lambda: (a.get("teile"), a.get("kollision")) == (b.get("teile"), b.get("kollision"))),
                            ("Materialien", mat, lambda: sorted(a.get("materialien") or []) == sorted(b.get("materialien") or []))):
        zeilen.append((name, f(a), f(b), not gleich()))
    return zeilen
