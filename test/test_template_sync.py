import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import ClientResponseError, ServerDisconnectedError
from tenacity import wait_none
from zabbix_utils import APIRequestError, ProcessingError

from zabbixci.cache.cache import Cache
from zabbixci.exceptions import ZabbixError
from zabbixci.handlers.synchronization import template_synchronization
from zabbixci.handlers.synchronization.template_synchronization import (
    EXPORT_ATTEMPTS,
    TemplateHandler,
)
from zabbixci.settings import ApplicationSettings

UUID = "d9ededebd590485b8e0f9561fb91de42"
SERVER_VERSION = "7.0.5"


def template_yaml(name: str, version: str = "7.0") -> str:
    return f"""zabbix_export:
  version: '{version}'
  templates:
  - uuid: {UUID}
    template: {name}
    name: {name}
    groups:
    - name: Templates
"""


def http_error(status: int) -> ClientResponseError:
    return ClientResponseError(
        SimpleNamespace(real_url="http://zabbix"),  # ty: ignore[invalid-argument-type]
        (),
        status=status,
    )


class TemplateSyncTestCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.settings = ApplicationSettings()
        self.settings.CACHE_PATH = directory.name
        self.settings.CREATE_TEMPLATE_GROUPS = False
        Cache(directory.name)

        self.zabbix = MagicMock()
        self.zabbix.get_server_version.return_value = SERVER_VERSION
        self.handler = TemplateHandler(self.zabbix, self.settings)

    def write(self, path: str, content: str) -> str:
        file = Path(self.settings.CACHE_PATH, "templates", path)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")
        return str(file)


class TestMovedTemplate(TemplateSyncTestCase):
    """
    A template that was moved in Git, so its file in the old location is exported from
    Zabbix but does not exist in Git
    """

    def pull(self, content: str) -> tuple[list[str], list[str], list[str]]:
        new_file = self.write("New/Moved.yaml", content)
        old_file = self.write("Old/Template.yaml", template_yaml("Template"))
        objects = [{"templateid": "1", "uuid": UUID, "hosts": "0", "templates": []}]

        imported, failed = self.handler.import_file_changes([new_file])
        deleted, _ = self.handler.delete_file_changes([old_file], objects)
        return imported, failed, deleted

    def test_other_version_is_not_deleted(self):
        result = self.pull(template_yaml("Moved", version="6.0"))

        self.assertEqual(result, ([], [], []))
        self.zabbix.import_template.assert_not_called()
        self.zabbix.delete_templates.assert_not_called()

    def test_blacklisted_name_is_not_deleted(self):
        self.settings.TEMPLATE_BLACKLIST = "Moved"

        self.assertEqual(self.pull(template_yaml("Moved")), ([], [], []))
        self.zabbix.delete_templates.assert_not_called()

    def test_same_version_is_imported(self):
        self.assertEqual(self.pull(template_yaml("Moved")), ([UUID], [], []))
        self.zabbix.delete_templates.assert_not_called()

    def test_failed_import_is_not_deleted(self):
        self.zabbix.import_template.side_effect = APIRequestError("Invalid")

        with self.assertLogs(level="ERROR"):
            result = self.pull(template_yaml("Moved"))

        self.assertEqual(result, ([], [UUID], []))
        self.zabbix.delete_templates.assert_not_called()

    def test_removed_template_is_deleted(self):
        file = self.write("Old/Template.yaml", template_yaml("Template"))
        objects = [{"templateid": "1", "uuid": UUID, "hosts": "0", "templates": []}]

        self.handler.import_file_changes([])
        self.assertEqual(
            self.handler.delete_file_changes([file], objects), (["Template"], [])
        )
        self.zabbix.delete_templates.assert_called_once_with(["1"])


class TestExportRetry(TemplateSyncTestCase):
    def setUp(self):
        super().setUp()

        wait = patch.object(template_synchronization, "EXPORT_WAIT", wait_none())
        wait.start()
        self.addCleanup(wait.stop)

    def export(self, *responses) -> AsyncMock:
        """
        Export templates, every response is the result or error of a single request
        """
        mock = AsyncMock(side_effect=responses)
        self.zabbix.export_template_async = mock
        templates = [{"templateid": "1", "host": "Template"}]
        asyncio.run(self.handler.zabbix_export(templates))
        return mock

    def test_temporary_errors_are_retried(self):
        for error in (
            http_error(502),
            http_error(429),
            ServerDisconnectedError(),
            TimeoutError(),
        ):
            with self.subTest(error=repr(error)), self.assertLogs(level="WARNING"):
                mock = self.export(error, {"result": template_yaml("Template")})
                self.assertEqual(mock.await_count, 2)

        self.assertTrue(
            Path(self.settings.CACHE_PATH, "templates", "Template.yaml").exists()
        )

    def test_retries_are_limited(self):
        with self.assertLogs(level="WARNING"), self.assertRaises(ZabbixError):
            self.export(*[http_error(502)] * (EXPORT_ATTEMPTS + 1))

        self.assertEqual(self.zabbix.export_template_async.await_count, EXPORT_ATTEMPTS)

    def test_errors_without_message_are_named(self):
        with (
            self.assertLogs(level="WARNING") as logs,
            self.assertRaisesRegex(ZabbixError, "Template: TimeoutError"),
        ):
            self.export(*[TimeoutError()] * EXPORT_ATTEMPTS)

        self.assertIn("exporting template Template", logs.output[0])
        self.assertIn("TimeoutError", logs.output[0])

    def test_permanent_errors_are_not_retried(self):
        for error in (
            APIRequestError("No permissions"),
            ProcessingError("Unable to parse json"),
            http_error(404),
        ):
            with (
                self.subTest(error=repr(error)),
                self.assertRaisesRegex(ZabbixError, "Could not export template"),
            ):
                self.export(error)

            self.zabbix.export_template_async.assert_awaited_once()

    def test_missing_template_does_not_stop_the_export(self):
        self.zabbix.export_template_async = AsyncMock(
            side_effect=[
                {"result": "zabbix_export:\n  version: '7.0'\n"},
                {"result": template_yaml("Template")},
            ]
        )

        with self.assertLogs(level="WARNING"):
            asyncio.run(
                self.handler.zabbix_export(
                    [
                        {"templateid": "1", "host": "Gone"},
                        {"templateid": "2", "host": "Template"},
                    ]
                )
            )

        self.assertTrue(
            Path(self.settings.CACHE_PATH, "templates", "Template.yaml").exists()
        )
