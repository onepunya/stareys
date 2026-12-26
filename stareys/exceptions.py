"""Stareys exception types."""

from __future__ import annotations


class StareysError(Exception):
    """Base class for all Stareys errors."""


class RuntimeUnavailableError(StareysError):
    """The bundled engine or one of its runtime dependencies is missing."""


class RuntimeStartError(StareysError):
    """The engine could not start or did not stop cleanly."""


class ClientStateError(StareysError):
    """The client lifecycle call is not valid in the current state."""


class BridgeCallError(StareysError):
    """An engine call failed (send, pairing code, and similar operations)."""

    def __init__(self, message: str, *, js_stack: str | None = None) -> None:
        super().__init__(message)
        self.js_stack = js_stack
