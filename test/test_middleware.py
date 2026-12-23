import asyncio
import logging
import unittest
from unittest.mock import AsyncMock, patch

from zabbixci import PullResult
from zabbixci.cli import run_zabbixci
from zabbixci.exceptions import GitError
from zabbixci.middleware import NextCall, apply_middleware
from zabbixci.results import RunResult
from zabbixci.settings import ApplicationSettings
from zabbixci.zabbixci import ZabbixCI


class RecordingMiddleware:
    def __init__(self, name: str, calls: list[str]):
        self.name = name
        self.calls = calls

    async def __call__(self, action: str, call_next: NextCall) -> RunResult:
        self.calls.append(f"{self.name} before {action}")

        try:
            return await call_next()
        finally:
            self.calls.append(f"{self.name} after {action}")


class ErrorLoggingMiddleware:
    async def __call__(self, action: str, call_next: NextCall) -> RunResult:
        try:
            return await call_next()
        finally:
            logging.getLogger("asyncio").error("Problem in the middleware")


class TestMiddleware(unittest.IsolatedAsyncioTestCase):
    async def test_order(self):
        calls: list[str] = []
        expected = PullResult()

        async def run():
            calls.append("run")
            return expected

        result = await apply_middleware(
            "pull",
            run,
            [RecordingMiddleware("outer", calls), RecordingMiddleware("inner", calls)],
        )

        self.assertIs(result, expected)
        self.assertEqual(
            calls,
            [
                "outer before pull",
                "inner before pull",
                "run",
                "inner after pull",
                "outer after pull",
            ],
        )

    async def test_without_middleware(self):
        expected = PullResult()
        run = AsyncMock(return_value=expected)
        self.assertIs(await apply_middleware("pull", run, []), expected)

    async def test_exception(self):
        calls: list[str] = []
        run = AsyncMock(side_effect=GitError("broken"))

        with self.assertRaises(GitError):
            await apply_middleware("push", run, [RecordingMiddleware("a", calls)])

        self.assertEqual(calls, ["a before push", "a after push"])


class TestExitCode(unittest.TestCase):
    def run_cli(self, synchronize) -> int:
        with (
            patch("zabbixci.cli.synchronize", synchronize),
            patch(
                "zabbixci.cli.create_middlewares",
                return_value=[ErrorLoggingMiddleware()],
            ),
            self.assertRaises(SystemExit) as raised,
        ):
            asyncio.run(run_zabbixci(ZabbixCI(ApplicationSettings()), "pull"))

        return int(raised.exception.code or 0)

    def test_middleware_errors_are_ignored(self):
        self.assertEqual(self.run_cli(AsyncMock(return_value=PullResult())), 0)

    def test_run_errors(self):
        async def logged_error(*_):
            logging.getLogger("zabbixci.test").error("broken")
            return PullResult()

        self.assertEqual(self.run_cli(logged_error), 1)
        self.assertEqual(self.run_cli(AsyncMock(side_effect=GitError("broken"))), 1)
