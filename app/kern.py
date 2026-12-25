"""Brücke zwischen Oberfläche und Kern (core/): fängt fehlende Teile freundlich ab.

Alle Aufrufe laufen über ``kern.rufe("projekte.liste")`` o. ä. und liefern ``(ok, wert)``.
Fehlt ein Modul oder eine Funktion oder wirft sie einen Fehler, ist ``ok`` False und ``wert``
ein deutscher Hinweistext – die Oberfläche zeigt ihn an, statt abzustürzen.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path


_gefunden: dict[str, str] = {}      # PF1: kurzer Name -> voller Modulname (spart die Fehlsuche z. B. core.dienste.pfade)


def modul(name: str):
    """Lädt core.dienste.<name> bzw. core.motoren.<name>; None wenn nicht vorhanden."""
    voll = _gefunden.get(name)
    if voll is not None:
        m = sys.modules.get(voll)
        if m is not None:
            return m
    for paket in ("core.dienste", "core.motoren", "core"):
        try:
            m = importlib.import_module(f"{paket}.{name}")
            _gefunden[name] = m.__name__
            return m
        except ModuleNotFoundError as e:
            if e.name != f"{paket}.{name}":
                return None  # Modul gefunden, aber dessen eigener Import fehlt
            continue
        except Exception:
            return None
    return None


def rufe(pfad: str, *args, **kw):
    """pfad = "modul.funktion". Rückgabe (ok, wert_oder_hinweis)."""
    mod_name, _, fn = pfad.rpartition(".")
    m = modul(mod_name)
    if m is None:
        return False, f"Der Baustein „{mod_name}“ ist noch nicht vorhanden."
    f = getattr(m, fn, None)
    if f is None:
        return False, f"Die Funktion „{pfad}“ gibt es noch nicht."
    try:
        return True, f(*args, **kw)
    except FileNotFoundError as e:
        return False, f"Nicht gefunden: {e}"
    except PermissionError as e:
        return False, str(e)
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"


def wert(pfad: str, *args, standard=None, **kw):
    """Wie rufe(), aber nur der Wert (bei Fehler ``standard``)."""
    ok, w = rufe(pfad, *args, **kw)
    return w if ok else standard


def werkstatt() -> Path:
    ok, w = rufe("pfade.werkstatt")
    if ok:
        return Path(w)
    return Path.home() / ".local/share/knetomati"


def projekt_dir(pid: str) -> Path | None:
    ok, p = rufe("projekte.projekt_pfad", pid)
    return Path(p) if ok else None
