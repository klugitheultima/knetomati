"""Kleines Ereignisprotokoll (für das Feedback) – nur im Speicher."""

from __future__ import annotations

import time

_zeilen: list[str] = []


def log(text: str) -> None:
    _zeilen.append(f"{time.strftime('%H:%M:%S')}  {text}")
    del _zeilen[:-300]


def text() -> str:
    return "\n".join(_zeilen)
