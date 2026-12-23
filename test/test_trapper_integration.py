import asyncio
import contextlib
import os
import time
import unittest
from pathlib import Path

import pytest

from zabbixci import PullResult
from zabbixci.exceptions import GitError
from zabbixci.middleware import TrapperMiddleware, apply_middleware
from zabbixci.results import AssetResult
from zabbixci.settings import ApplicationSettings
from zabbixci.zabbix import ZabbixConstants
from zabbixci.zabbixci import ZabbixCI

HOST = "zabbixci-trapper-test"
TEMPLATE = "ZabbixCI by Zabbix trapper"
TIMEOUT = 90


@pytest.mark.integration
class TestTrapperIntegration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.settings = ApplicationSettings()
        self.settings.ZABBIX_URL = os.environ["ZABBIX_URL"]
        self.settings.ZABBIX_TOKEN = os.environ["ZABBIX_TOKEN"]
        self.settings.SKIP_VERSION_CHECK = True
        self.settings.TRAPPER_HOST = HOST

        self.zci = ZabbixCI(self.settings)
        await self.zci.create_zabbix()
        self.addAsyncCleanup(self.zci._zabbix.zapi.client_session.close)

        if (
            self.zci._zabbix.api_version
            < ZabbixConstants.HISTORY_PUSH_SUPPORTED_VERSION
        ):
            self.skipTest("history.push requires Zabbix 7.0")

        self.remove()
        self.addCleanup(self.remove)

        source = Path("templates/zabbixci_by_zabbix_trapper.yaml").read_text("utf-8")

        create = {"createMissing": True, "updateExisting": True}
        self.call(
            "configuration.import",
            {
                "format": "yaml",
                "source": source,
                "rules": {
                    "template_groups": {"createMissing": True},
                    "templates": create,
                    "items": create,
                    "triggers": create,
                    "valueMaps": create,
                },
            },
        )
        template = self.call("template.get", {"filter": {"host": [TEMPLATE]}})[0]
        group = self.call("hostgroup.get", {"limit": 1})[0]
        self.call(
            "host.create",
            {
                "host": HOST,
                "groups": [{"groupid": group["groupid"]}],
                "templates": [{"templateid": template["templateid"]}],
            },
        )

    def call(self, method: str, params):
        return self.zci._zabbix.zapi.send_sync_request(method, params)["result"]

    def remove(self):
        for host in self.call("host.get", {"filter": {"host": [HOST]}}):
            self.call("host.delete", [host["hostid"]])

        for template in self.call("template.get", {"filter": {"host": [TEMPLATE]}}):
            self.call("template.delete", [template["templateid"]])

    def last_values(self) -> dict[str, str]:
        items = self.call(
            "item.get",
            {"host": HOST, "output": ["key_", "lastvalue", "state", "error"]},
        )

        for item in items:
            self.assertEqual(item["state"], "0", f"{item['key_']}: {item['error']}")

        return {item["key_"]: item["lastvalue"] for item in items}

    def wait_for(self, condition, message: str):
        deadline = time.monotonic() + TIMEOUT

        while not condition():
            self.assertLess(time.monotonic(), deadline, message)
            time.sleep(1)

    async def report(self, run):
        """
        Report a run, retrying until the server has the new host in its configuration
        """
        deadline = time.monotonic() + TIMEOUT

        while True:
            with (
                self.assertLogs("zabbixci.middleware", "INFO") as logs,
                contextlib.suppress(GitError),
            ):
                await apply_middleware("pull", run, [TrapperMiddleware(self.settings)])

            if all(record.levelname == "INFO" for record in logs.records):
                return

            self.assertLess(time.monotonic(), deadline, str(logs.output))
            await asyncio.sleep(2)

    def problems(self) -> set[str]:
        triggers = self.call(
            "trigger.get",
            {"host": HOST, "filter": {"value": 1}, "output": ["description"]},
        )
        return {trigger["description"] for trigger in triggers}

    async def test_report(self):
        async def failed():
            raise GitError("remote is gone")

        async def success():
            return PullResult(templates=AssetResult(["a", "b"], ["c"]))

        await self.report(failed)
        self.wait_for(
            lambda: "ZabbixCI: Pull failed" in self.problems(), "No problem created"
        )
        values = self.last_values()
        self.assertEqual(values["zabbixci.run.status[pull]"], "2")
        self.assertEqual(values["zabbixci.run.error[pull]"], "GitError: remote is gone")
        self.assertIn("Run failed: GitError", values["zabbixci.log"])

        await self.report(success)
        self.wait_for(lambda: not self.problems(), "Problem was not resolved")
        values = self.last_values()
        self.assertEqual(values["zabbixci.run.status[pull]"], "0")
        self.assertEqual(values["zabbixci.templates.imported[pull]"], "2")
        self.assertEqual(values["zabbixci.templates.deleted[pull]"], "1")
