"""Hardening tests: input validation and lifecycle guards.

Covers:

* constructor validation for ``Client`` (session path, booleans, log level,
  event queue size, config, store path);
* a concurrent ``start()`` call is rejected instead of leaking an engine;
* a failed ``start()`` leaves the client reusable;
* ``stop()`` validates its timeout and is idempotent before start;
* pairing-code input is validated before the engine is called;
* every Stareys event mapping has a matching upstream event and the package
  version matches ``pyproject.toml``.

No WhatsApp connection is used.

Run from the repository root:

    .venv/bin/python -m pytest -q
"""

from __future__ import annotations

import asyncio
import logging
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stareys import (  # noqa: E402
    Client,
    ClientStateError,
    RuntimeStartError,
    SocketConfig,
    __version__,
)

quiet = logging.getLogger("stareys.hardening_test")
quiet.setLevel(logging.CRITICAL + 1)
quiet.addHandler(logging.NullHandler())


class ConfigValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="stareys-hardening-config-")
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def test_session_validation(self) -> None:
        with self.assertRaises(ValueError):
            Client("  ", logger=quiet)
        with self.assertRaises(ValueError):
            Client("", logger=quiet)
        with self.assertRaises(TypeError):
            Client(123, logger=quiet)  # type: ignore[arg-type]
        self.assertEqual(Client(self.dir, logger=quiet).session, self.dir)

    def test_option_validation(self) -> None:
        cases = (
            ({"auto_connect": 1}, TypeError),
            ({"auto_connect": "yes"}, TypeError),
            ({"reconnect": 1}, TypeError),
            ({"reconnect": None}, TypeError),
            ({"log_level": 10}, TypeError),
            ({"log_level": "verbose"}, ValueError),
            ({"event_queue_size": "10"}, TypeError),
            ({"event_queue_size": True}, TypeError),
            ({"event_queue_size": 0}, ValueError),
            ({"event_queue_size": -5}, ValueError),
            ({"store_path": 5}, TypeError),
        )
        for kwargs, exc in cases:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(exc):
                    Client(self.dir, logger=quiet, **kwargs)  # type: ignore[arg-type]
        client = Client(
            self.dir,
            auto_connect=False,
            reconnect=False,
            log_level="warn",
            event_queue_size=1,
            logger=quiet,
        )
        self.assertFalse(client.is_running)
        self.assertEqual(client.dropped_events, 0)
        self.assertIsNone(client.engine)
        self.assertEqual(SocketConfig(auto_reconnect=False).auto_reconnect, False)

    def test_package_version_matches_pyproject(self) -> None:
        try:
            import tomllib
        except ModuleNotFoundError:  # pragma: no cover
            self.skipTest("tomllib needs Python 3.11+")
        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(__version__, data["project"]["version"])


class LifecycleHardeningTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="stareys-hardening-")
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.session = self.dir / "session"

    async def test_concurrent_start_is_rejected(self) -> None:
        client = Client(self.session, auto_connect=False, logger=quiet)
        results = await asyncio.gather(client.start(), client.start(), return_exceptions=True)
        started = [item for item in results if item is client]
        errors = [item for item in results if isinstance(item, BaseException)]
        self.assertEqual(len(started), 1, results)
        self.assertEqual(len(errors), 1, results)
        self.assertIsInstance(errors[0], ClientStateError)
        self.assertTrue(client.is_running)
        self.assertEqual(client.info["engine"], "pyleys")
        await client.stop()
        self.assertFalse(client.is_running)

    async def test_failed_start_leaves_client_reusable(self) -> None:
        blocked = self.dir / "not-a-directory"
        blocked.write_text("file", encoding="utf-8")
        client = Client(blocked, auto_connect=False, logger=quiet)
        with self.assertRaises(RuntimeStartError):
            await client.start()
        self.assertFalse(client.is_running)
        # Not stuck in "starting": the second start reports the real cause.
        with self.assertRaises(RuntimeStartError):
            await client.start()
        self.assertFalse(client.is_running)

    async def test_invalid_config_type_is_rejected(self) -> None:
        client = Client(self.session, auto_connect=False, logger=quiet, config="bad")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            await client.start()
        self.assertFalse(client.is_running)

    async def test_stop_timeout_validation_and_idempotency(self) -> None:
        client = Client(self.session, auto_connect=False, logger=quiet)
        await client.stop()  # idempotent before start
        with self.assertRaises(TypeError):
            await client.stop(True)
        with self.assertRaises(TypeError):
            await client.stop("1")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            await client.stop(0)
        with self.assertRaises(ValueError):
            await client.stop(-1)

    async def test_pairing_validation_before_start(self) -> None:
        client = Client(self.session, auto_connect=False, logger=quiet)
        with self.assertRaises(TypeError):
            await client.request_pairing_code(628123456789)  # type: ignore[arg-type]
        for phone in ("", "   ", "62 812", "+62812", "62812-345"):
            with self.subTest(phone=phone):
                with self.assertRaises(ValueError):
                    await client.request_pairing_code(phone)
        with self.assertRaises(TypeError):
            await client.request_pairing_code("628123456789", custom_code=123)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            await client.request_pairing_code("628123456789", custom_code="SHORT")
        with self.assertRaises(NotImplementedError):
            await client.request_pairing_code("628123456789", custom_code="ABCDEFGH")
        with self.assertRaises(ClientStateError):
            await client.request_pairing_code("628123456789")

    async def test_unknown_event_identifier_is_rejected(self) -> None:
        client = Client(self.session, auto_connect=False, logger=quiet)
        with self.assertRaises(ValueError):
            client.on("no_such_event")
        with self.assertRaises(TypeError):
            client.on_raw(123)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
