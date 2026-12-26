"""Shared engine types: the raw upstream event object."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RawEvent:
    """One upstream engine event with a JSON-safe payload and JSON text."""

    name: str  # upstream event name, for example "messages.upsert"
    data: Any  # JSON-safe Python copy of the payload
    raw: str  # JSON text of ``data``


__all__ = ["RawEvent"]
