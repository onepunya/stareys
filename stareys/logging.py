"""Logging for Stareys.

Stareys attaches a ``NullHandler`` to the ``stareys`` logger, so applications
configure logging as usual::

    import logging
    logging.basicConfig(level=logging.INFO)

Event payloads are never logged at INFO or above. Payloads can contain
message content, QR codes and authentication material; Stareys logs event
names and handler errors only.
"""

from __future__ import annotations

import logging

PACKAGE_LOGGER = "stareys"

_package_logger = logging.getLogger(PACKAGE_LOGGER)
if not _package_logger.handlers:
    _package_logger.addHandler(logging.NullHandler())


def get_logger(name: str) -> logging.Logger:
    """Return a Stareys logger under the ``stareys`` namespace."""
    if name == PACKAGE_LOGGER or name.startswith(PACKAGE_LOGGER + "."):
        return logging.getLogger(name)
    return logging.getLogger(f"{PACKAGE_LOGGER}.{name}")


__all__ = ["PACKAGE_LOGGER", "get_logger"]
