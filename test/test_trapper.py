import asyncio
import json
import logging
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from ruamel.yaml import YAML

from zabbixci import PullResult, PushResult
from zabbixci.cli import run_zabbixci
from zabbixci.exceptions import ConfigurationError, GitError
from zabbixci.middleware import TrapperMiddleware, apply_middleware
from zabbixci.results import AssetResult
from zabbixci.settings import ApplicationSettings
from zabbixci.zabbixci import ZabbixCI

run_logger = logging.getLogger("zabbixci.test")


def create_settings(**kwargs) -> ApplicationSettings:
    settings = ApplicationSettings()
    settings.TRAPPER = True

    for key, value in kwargs.items():
        setattr(settings, key, value)

    return settings


class TestTrapper(unittest.IsolatedAsyncioTestCase):
    async def report(self, run, action="pull", **settings):
        """
        Run an action and return the reported result and logs
        """
        middleware = TrapperMiddleware(create_settings(**settings))

        with patch.object(middleware, "_send", AsyncMock()) as send:
            try:
                await apply_middleware(action, run, [middleware])
            finally:
                self.values = send.await_args.args[0] if send.await_args else []

        self.run_value = json.loads(self.values[0]["value"]) if self.values else None
        return self.run_value

    async def test_success(self):
        async def run():
            run_logger.info("not reported")
            run_logger.warning("careful")
            return PullResult(scripts=AssetResult(["a"]))

        report = await self.report(run)

        self.assertEqual(report["status"], 0)
        self.assertEqual(report["changed"], 1)
        self.assertEqual(report["warnings"], 1)
        self.assertEqual(report["scripts"]["imported"], 1)
        self.assertEqual(self.values[0]["key"], "zabbixci.run[pull]")
        self.assertEqual(
            [(v["host"], v["key"], v["value"]) for v in self.values[1:]],
            [
                (
                    "ZabbixCI",
                    "zabbixci.log",
                    "[WARNING] [pull] zabbixci.test: careful",
                )
            ],
        )

    async def test_logged_error(self):
        async def run():
            run_logger.error("broken")
            return PushResult()

        report = await self.report(run, "push")
        self.assertEqual((report["status"], report["errors"]), (1, 1))

    async def test_exception(self):
        async def run():
            raise GitError("no access to https://user:secret@example.com/repo.git")

        middleware = TrapperMiddleware(create_settings())

        with (
            patch.object(middleware, "_send", AsyncMock()) as send,
            self.assertRaises(GitError),
        ):
            await apply_middleware("pull", run, [middleware])

        send.assert_awaited_once()
        values = send.await_args_list[0].args[0]
        report = json.loads(values[0]["value"])
        self.assertEqual(report["status"], 2)
        self.assertEqual(
            report["error"],
            "GitError: no access to https://********@example.com/repo.git",
        )
        self.assertNotIn("changed", report)
        self.assertNotIn("user:secret", json.dumps(values))
        self.assertEqual(len(values), 2)

    async def test_log_level(self):
        source = logging.getLogger("zabbixci")
        source.setLevel(logging.WARNING)
        self.addCleanup(source.setLevel, logging.NOTSET)

        async def run():
            run_logger.debug("debug")
            run_logger.info("\x1b[92minfo\x1b[0m my-long-token")
            run_logger.warning("warning")
            return PullResult()

        await self.report(run, TRAPPER_LOG_LEVEL="info", ZABBIX_TOKEN="my-long-token")  # noqa: S106
        self.assertEqual(
            [v["value"].split(": ")[1] for v in self.values[1:]],
            ["info ********", "warning"],
        )
        self.assertEqual(source.level, logging.WARNING)

        # Warnings are counted when only errors are sent
        report = await self.report(run, TRAPPER_LOG_LEVEL="ERROR")
        self.assertEqual(report["warnings"], 1)
        self.assertEqual(len(self.values), 1)

    async def test_unique_timestamps(self):
        async def run():
            for _ in range(600):
                record = logging.makeLogRecord(
                    {"name": "zabbixci.test", "levelno": logging.WARNING, "msg": "a"}
                )
                record.created = 1_700_000_000.0
                run_logger.handle(record)
            return PullResult()

        report = await self.report(run)
        times = [(v["clock"], v["ns"]) for v in self.values[1:]]
        self.assertEqual(len(times), 500)
        self.assertEqual(len(set(times)), 500)
        self.assertEqual(report["logs_dropped"], 100)

    async def test_dry_run(self):
        async def run():
            return PullResult(dry_run=True)

        self.assertIsNone(await self.report(run, DRY_RUN=True))

    async def test_send_failure(self):
        """
        Failing to report does not affect the run
        """

        async def run():
            return PullResult(images=AssetResult(["a"]))

        middleware = TrapperMiddleware(create_settings())

        for error in (OSError("unreachable"), SystemExit(1)):
            with (
                self.subTest(error=error),
                patch.object(middleware, "_send", AsyncMock(side_effect=error)),
                self.assertLogs("zabbixci.middleware", "WARNING"),
            ):
                self.assertTrue(await apply_middleware("pull", run, [middleware]))

    async def test_rejected_values(self):
        middleware = TrapperMiddleware(create_settings())

        async def create_zabbix(zabbixci: ZabbixCI):
            zabbixci._zabbix = MagicMock(api_version=7.0)
            zabbixci._zabbix.zapi.logout = AsyncMock()
            zabbixci._zabbix.zapi.client_session.close = AsyncMock()
            zabbixci._zabbix.push_history.return_value = {
                "response": "success",
                "data": [{"itemid": "1"}, {"error": "Item is disabled."}],
            }

        with (
            patch.object(ZabbixCI, "create_zabbix", create_zabbix),
            self.assertLogs("zabbixci.middleware", "WARNING") as logs,
        ):
            await middleware._send([{}, {}])

        self.assertIn("rejected 1 of 2 values", logs.output[0])
        self.assertIn("Item is disabled.", logs.output[0])

    def test_connection_settings(self):
        main = {"ZABBIX_URL": "http://main", "ZABBIX_TOKEN": "main"}

        settings = TrapperMiddleware(create_settings(**main)).connection_settings
        self.assertEqual(settings.ZABBIX_URL, "http://main")
        self.assertEqual(settings.ZABBIX_TOKEN, "main")

        # A different server never receives the credentials of the main server
        with self.assertRaises(ConfigurationError):
            TrapperMiddleware(create_settings(**main, TRAPPER_ZABBIX_URL="http://b"))

        settings = TrapperMiddleware(
            create_settings(
                **main,
                ZABBIX_KWARGS={"http_password": "main"},
                TRAPPER_ZABBIX_URL="http://b",
                TRAPPER_ZABBIX_USER="user",
                TRAPPER_ZABBIX_PASSWORD="password",  # noqa: S106
            )
        ).connection_settings
        self.assertEqual(settings.ZABBIX_URL, "http://b")
        self.assertEqual(settings.ZABBIX_USER, "user")
        self.assertIsNone(settings.ZABBIX_TOKEN)
        self.assertEqual(settings.ZABBIX_KWARGS, {})

    def test_invalid_log_level(self):
        with self.assertRaises(ConfigurationError):
            TrapperMiddleware(create_settings(TRAPPER_LOG_LEVEL="LOUD"))


class TestExitCode(unittest.TestCase):
    def test_report_does_not_change_exit_code(self):
        async def send(*_):
            # Logged by aiohttp when the connection to Zabbix failed
            logging.getLogger("asyncio").error("Unclosed client session")
            raise SystemExit(1)

        for error, code in ((None, 0), (GitError("broken"), 1)):
            zabbixci = ZabbixCI(create_settings())

            with (
                self.subTest(code=code),
                patch("zabbixci.cli.synchronize", AsyncMock(side_effect=error)) as run,
                patch.object(TrapperMiddleware, "_send", send),
                self.assertRaises(SystemExit) as raised,
            ):
                run.return_value = PullResult()
                asyncio.run(run_zabbixci(zabbixci, "pull"))

            self.assertEqual(raised.exception.code or 0, code)

    def test_logged_error_sets_exit_code(self):
        async def run(*_):
            run_logger.error("broken")
            return PullResult()

        with (
            patch("zabbixci.cli.synchronize", run),
            patch.object(TrapperMiddleware, "_send", AsyncMock()),
            self.assertRaises(SystemExit) as raised,
        ):
            asyncio.run(run_zabbixci(ZabbixCI(create_settings()), "pull"))

        self.assertEqual(raised.exception.code, 1)


class TestTemplateFile(unittest.TestCase):
    def test_paths_exist_in_report(self):
        """
        Every value the template extracts is part of the report
        """
        with open(
            "templates/zabbixci_by_zabbix_trapper.yaml", encoding="utf-8"
        ) as file:
            export = YAML(typ="safe").load(file)["zabbix_export"]

        base = ["version", "status", "error", "duration", "warnings", "errors"]
        reports = {
            "zabbixci.run[pull]": PullResult().stats(),
            "zabbixci.run[push]": PushResult().stats(),
        }
        items = export["templates"][0]["items"]
        dependent = [i for i in items if i["type"] == "DEPENDENT"]
        self.assertTrue(dependent)

        for item in dependent:
            with self.subTest(item["key"]):
                value: dict = {
                    **dict.fromkeys([*base, "changed"], 0),
                    **reports[item["master_item"]["key"]],
                }
                path = item["preprocessing"][0]["parameters"][0]

                for part in path.removeprefix("$.").split("."):
                    self.assertIn(part, value)
                    value = value[part]
